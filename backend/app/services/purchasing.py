"""خرید (بخش ۸.۱ spec): درخواست خرید ← سفارش خرید و تأیید ← دریافت کالا ← رسید انبار و بدهی تأمین‌کننده.

- درخواست خرید قطعی از کسری مواد سفارش ساخته می‌شود (بدون AI).
- هر درخواست حداکثر یک سفارش خرید دارد (همهٔ اقلام از یک تأمین‌کننده)؛ وضعیت درخواست از سفارش خرید تبعیت می‌کند.
- انتخاب تأمین‌کننده/قیمت و تأیید فقط با مجوز purchase.approve.
- هر دریافت (کامل یا جزئی): رسید انبار برای هر قلم + یک سند بدهی (financial_entries، نوع expense، پیش‌نویس) به‌ازای
  همان دریافت؛ همه در یک تراکنش. دریافت بیش از مقدار سفارش رد می‌شود.
- بعد از دریافت، سفارش فروش در «در انتظار خرید» می‌تواند دوباره مواد را بررسی کند و به materials_allocated برود.
"""
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.timeutil import local_today
from app.models import (
    FinancialEntry, Material, PurchaseOrder, PurchaseOrderItem, PurchaseRequest, PurchaseRequestItem, Supplier, User,
)
from app.services import audit, finance, inventory
from app.services import auth as auth_service
from app.services import orders as orders_service
from app.services import planning
from app.services.inventory import ZERO, fmt

STATUS_LABELS = {
    "requested": "درخواست‌شده",
    "approved": "تأییدشده",
    "partially_received": "دریافت جزئی",
    "received": "دریافت‌شده",
    "payable_recorded": "بدهی ثبت‌شده",
}

# requested → approved → partially_received → received → payable_recorded
# (دریافت کامل همان لحظه بدهی را هم ثبت می‌کند؛ approved می‌تواند مستقیم به received برود)
TRANSITIONS: dict[str, frozenset[str]] = {
    "requested": frozenset({"approved"}),
    "approved": frozenset({"partially_received", "received"}),
    "partially_received": frozenset({"received"}),
    "received": frozenset({"payable_recorded"}),
    "payable_recorded": frozenset(),
}
OPEN_REQUEST_STATUSES = frozenset({"requested", "approved", "partially_received", "received"})
RECEIVABLE = frozenset({"approved", "partially_received"})


def require_transition(current: str, to: str) -> None:
    if to not in TRANSITIONS.get(current, frozenset()):
        raise AppError(
            409, "invalid_transition", f"انتقال از «{STATUS_LABELS[current]}» به «{STATUS_LABELS[to]}» مجاز نیست.",
        )


def _money(qty: Decimal, unit_price: int) -> int:
    return int((qty * unit_price).quantize(Decimal(1), rounding=ROUND_HALF_UP))


# ---------- درخواست خرید ----------

def _request_items(db: Session, request_id: int) -> list[PurchaseRequestItem]:
    return list(db.scalars(select(PurchaseRequestItem).where(PurchaseRequestItem.request_id == request_id).order_by(PurchaseRequestItem.id)))


def _request_view(db: Session, req: PurchaseRequest) -> dict:
    rows = db.execute(
        select(PurchaseRequestItem, Material)
        .join(Material, Material.id == PurchaseRequestItem.material_id)
        .where(PurchaseRequestItem.request_id == req.id)
        .order_by(PurchaseRequestItem.id)
    ).all()
    po_id = db.scalar(select(PurchaseOrder.id).where(PurchaseOrder.request_id == req.id))
    return {
        "id": req.id, "order_id": req.order_id, "status": req.status, "created_at": req.created_at,
        "purchase_order_id": po_id,
        "items": [{"material_id": m.id, "material_name": m.name, "unit": m.unit, "qty": i.qty} for i, m in rows],
    }


def _request_snapshot(db: Session, req: PurchaseRequest) -> dict:
    return audit.snapshot(req) | {"items": [audit.snapshot(i) for i in _request_items(db, req.id)]}


def _load_request(db: Session, request_id: int, lock: bool = False) -> PurchaseRequest:
    stmt = select(PurchaseRequest).where(PurchaseRequest.id == request_id)
    if lock:
        stmt = stmt.with_for_update()
    req = db.scalar(stmt)
    if req is None:
        raise AppError(404, "request_not_found", "درخواست خرید پیدا نشد.")
    return req


def create_request(db: Session, actor: User, ip: str | None, order_id: int) -> dict:
    """ساخت قطعی درخواست خرید از کسری مواد سفارشِ «در انتظار خرید»."""
    order = orders_service.load_order(db, order_id, lock=True)
    if order.status != "waiting_purchase":
        raise AppError(
            409, "order_not_waiting_purchase",
            f"ثبت درخواست خرید فقط برای سفارش «{orders_service.STATUS_LABELS['waiting_purchase']}» ممکن است "
            f"(وضعیت فعلی: «{orders_service.STATUS_LABELS[order.status]}»).",
        )
    open_request = db.scalar(
        select(PurchaseRequest.id).where(PurchaseRequest.order_id == order_id, PurchaseRequest.status.in_(OPEN_REQUEST_STATUSES))
    )
    if open_request is not None:
        raise AppError(409, "request_exists", f"برای این سفارش درخواست خرید باز (شمارهٔ {open_request}) وجود دارد.")
    shortages = [line for line in planning.material_lines(db, order_id) if line["shortfall"] > 0]
    if not shortages:
        raise AppError(409, "no_shortfall", "این سفارش کسری مواد ندارد؛ نیاز مواد را دوباره بررسی کنید.")

    req = PurchaseRequest(order_id=order_id, status="requested", created_by=actor.id)
    db.add(req)
    db.flush()
    db.add_all([
        PurchaseRequestItem(request_id=req.id, material_id=line["material_id"], qty=line["shortfall"], created_by=actor.id)
        for line in shortages
    ])
    db.flush()
    audit.record(
        db, user_id=actor.id, action="purchase_request.create", entity="purchase_request", entity_id=req.id,
        before=None, after=_request_snapshot(db, req), ip=ip,
    )
    db.commit()
    return _request_view(db, req)


def get_request(db: Session, request_id: int) -> dict:
    return _request_view(db, _load_request(db, request_id))


def list_requests(db: Session, *, status: str | None, order_id: int | None, limit: int, offset: int) -> tuple[list[dict], int]:
    conditions = []
    if status:
        conditions.append(PurchaseRequest.status == status)
    if order_id is not None:
        conditions.append(PurchaseRequest.order_id == order_id)
    total = db.scalar(select(func.count()).select_from(PurchaseRequest).where(*conditions)) or 0
    rows = db.scalars(select(PurchaseRequest).where(*conditions).order_by(PurchaseRequest.id.desc()).limit(limit).offset(offset))
    return [_request_view(db, r) for r in rows], total


def _set_request_status(db: Session, actor: User, ip: str | None, req: PurchaseRequest | None, to: str) -> None:
    """وضعیت درخواست از سفارش خرید تبعیت می‌کند و تغییرش جداگانه ممیزی می‌شود."""
    if req is None or req.status == to:
        return
    before = audit.snapshot(req)
    req.status = to
    db.flush()
    db.refresh(req)
    audit.record(
        db, user_id=actor.id, action="purchase_request.status", entity="purchase_request", entity_id=req.id,
        before=before, after=audit.snapshot(req), ip=ip,
    )


# ---------- سفارش خرید ----------

def _po_items(db: Session, po_id: int) -> list[PurchaseOrderItem]:
    return list(db.scalars(select(PurchaseOrderItem).where(PurchaseOrderItem.purchase_order_id == po_id).order_by(PurchaseOrderItem.id)))


def _po_snapshot(db: Session, po: PurchaseOrder) -> dict:
    return audit.snapshot(po) | {"items": [audit.snapshot(i) for i in _po_items(db, po.id)]}


def _load_po(db: Session, po_id: int, lock: bool = False) -> PurchaseOrder:
    stmt = select(PurchaseOrder).where(PurchaseOrder.id == po_id)
    if lock:
        stmt = stmt.with_for_update()
    po = db.scalar(stmt)
    if po is None:
        raise AppError(404, "purchase_order_not_found", "سفارش خرید پیدا نشد.")
    return po


def _po_actions(db: Session, user: User, po: PurchaseOrder) -> list[str]:
    can = lambda code: auth_service.has_permission(db, user, code)  # noqa: E731
    actions = []
    if po.status == "requested" and can("purchase.approve"):
        actions.append("approve")
    if po.status in RECEIVABLE and can("purchase:receive"):
        actions.append("receive")
    return actions


def get_order(db: Session, user: User, po_id: int) -> dict:
    po = _load_po(db, po_id)
    req = db.get(PurchaseRequest, po.request_id) if po.request_id else None
    supplier = db.get(Supplier, po.supplier_id)
    rows = db.execute(
        select(PurchaseOrderItem, Material)
        .join(Material, Material.id == PurchaseOrderItem.material_id)
        .where(PurchaseOrderItem.purchase_order_id == po.id)
        .order_by(PurchaseOrderItem.id)
    ).all()
    items = [
        {
            "id": i.id, "material_id": m.id, "material_name": m.name, "unit": m.unit, "qty": i.qty,
            "unit_price": i.unit_price, "received_qty": i.received_qty, "remaining_qty": i.qty - i.received_qty,
            "line_total": _money(i.qty, i.unit_price),
        }
        for i, m in rows
    ]
    return {
        "id": po.id, "request_id": po.request_id, "order_id": req.order_id if req else None,
        "supplier_id": po.supplier_id, "supplier_name": supplier.name, "status": po.status,
        "approved_by": po.approved_by, "approved_at": po.approved_at, "created_at": po.created_at,
        "total_amount": sum(i["line_total"] for i in items),
        "received_amount": sum(_money(i.received_qty, i.unit_price) for i, _ in rows),
        "items": items, "actions": _po_actions(db, user, po),
    }


def list_orders(db: Session, *, status: str | None, limit: int, offset: int) -> tuple[list[dict], int]:
    conditions = [PurchaseOrder.status == status] if status else []
    total = db.scalar(select(func.count()).select_from(PurchaseOrder).where(*conditions)) or 0
    rows = db.execute(
        select(PurchaseOrder, Supplier.name, PurchaseRequest.order_id)
        .join(Supplier, Supplier.id == PurchaseOrder.supplier_id)
        .outerjoin(PurchaseRequest, PurchaseRequest.id == PurchaseOrder.request_id)
        .where(*conditions).order_by(PurchaseOrder.id.desc()).limit(limit).offset(offset)
    ).all()
    result = []
    for po, supplier_name, order_id in rows:
        items = _po_items(db, po.id)
        result.append({
            "id": po.id, "request_id": po.request_id, "order_id": order_id, "supplier_name": supplier_name,
            "status": po.status, "total_amount": sum(_money(i.qty, i.unit_price) for i in items),
            "items_count": len(items), "received_items_count": sum(1 for i in items if i.received_qty == i.qty),
            "created_at": po.created_at,
        })
    return result, total


def create_order(db: Session, actor: User, ip: str | None, data: dict) -> dict:
    """انتخاب تأمین‌کننده و قیمت برای یک درخواست خرید (سفارش خرید «درخواست‌شده»؛ تأیید جداست)."""
    req = _load_request(db, data["request_id"], lock=True)
    if db.scalar(select(PurchaseOrder.id).where(PurchaseOrder.request_id == req.id)) is not None:
        raise AppError(409, "purchase_order_exists", "برای این درخواست قبلاً سفارش خرید ثبت شده است.")
    if req.status != "requested":
        raise AppError(409, "invalid_transition", f"درخواست در وضعیت «{STATUS_LABELS[req.status]}» است و سفارش خرید تازه نمی‌پذیرد.")
    supplier = db.get(Supplier, data["supplier_id"])
    if supplier is None:
        raise AppError(422, "supplier_not_found", "تأمین‌کنندهٔ انتخاب‌شده وجود ندارد.")
    if not supplier.is_active:
        raise AppError(422, "supplier_inactive", "تأمین‌کنندهٔ انتخاب‌شده غیرفعال است.")

    wanted = {i.material_id: i.qty for i in _request_items(db, req.id)}
    given = [i["material_id"] for i in data["items"]]
    if len(set(given)) != len(given) or set(given) != set(wanted):
        raise AppError(422, "items_mismatch", "سفارش خرید باید دقیقاً شامل همهٔ مواد درخواست باشد (هر ماده یک‌بار).")
    for item in data["items"]:
        material = db.get(Material, item["material_id"])
        if not material.is_active:
            raise AppError(422, "material_inactive", f"ماده «{material.name}» غیرفعال است.")
        if item.get("qty") is not None and item["qty"] < wanted[item["material_id"]]:
            raise AppError(
                422, "qty_below_request",
                f"مقدار سفارش «{material.name}» نمی‌تواند کمتر از مقدار درخواست ({fmt(wanted[item['material_id']])} {material.unit}) باشد.",
            )

    po = PurchaseOrder(request_id=req.id, supplier_id=supplier.id, status="requested", created_by=actor.id)
    db.add(po)
    db.flush()
    db.add_all([
        PurchaseOrderItem(
            purchase_order_id=po.id, material_id=i["material_id"], qty=i.get("qty") or wanted[i["material_id"]],
            unit_price=i["unit_price"], received_qty=ZERO, created_by=actor.id,
        )
        for i in data["items"]
    ])
    db.flush()
    audit.record(
        db, user_id=actor.id, action="purchase_order.create", entity="purchase_order", entity_id=po.id,
        before=None, after=_po_snapshot(db, po), ip=ip,
    )
    db.commit()
    return get_order(db, actor, po.id)


def approve_order(db: Session, actor: User, ip: str | None, po_id: int) -> dict:
    """تأیید سفارش خرید، تأمین‌کننده و قیمت‌ها (purchase.approve)."""
    po = _load_po(db, po_id, lock=True)
    require_transition(po.status, "approved")
    before = _po_snapshot(db, po)
    po.status = "approved"
    po.approved_by = actor.id
    po.approved_at = datetime.now(timezone.utc)
    db.flush()
    db.refresh(po)
    audit.record(db, user_id=actor.id, action="purchase_order.approve", entity="purchase_order", entity_id=po.id, before=before, after=_po_snapshot(db, po), ip=ip)
    _set_request_status(db, actor, ip, db.get(PurchaseRequest, po.request_id) if po.request_id else None, "approved")
    db.commit()
    return get_order(db, actor, po.id)


def receive(db: Session, actor: User, ip: str | None, po_id: int, lines: list[dict]) -> dict:
    """دریافت کالا (کامل/جزئی): رسید انبار + سند بدهی تأمین‌کننده؛ بیش از باقی‌ماندهٔ سفارش رد می‌شود."""
    po = _load_po(db, po_id, lock=True)  # قفل: دو دریافت هم‌زمان نمی‌توانند از مقدار سفارش بگذرند
    if po.status not in RECEIVABLE:
        raise AppError(409, "invalid_transition", f"دریافت کالا برای سفارش خرید در وضعیت «{STATUS_LABELS[po.status]}» مجاز نیست.")
    ids = [line["item_id"] for line in lines]
    if len(set(ids)) != len(ids):
        raise AppError(422, "duplicate_item", "هر قلم فقط یک‌بار در یک دریافت می‌آید.")
    items = {i.id: i for i in _po_items(db, po.id)}
    materials = {m.id: m for m in db.scalars(select(Material).where(Material.id.in_([i.material_id for i in items.values()])))}
    for line in lines:  # همهٔ کنترل‌ها قبل از اولین نوشتن
        item = items.get(line["item_id"])
        if item is None:
            raise AppError(422, "item_not_found", "قلم انتخاب‌شده متعلق به این سفارش خرید نیست.")
        remaining = item.qty - item.received_qty
        if line["qty"] > remaining:
            m = materials[item.material_id]
            raise AppError(
                409, "over_receipt",
                f"مقدار دریافتی «{m.name}» بیشتر از باقی‌ماندهٔ سفارش است (باقی‌مانده: {fmt(remaining)} {m.unit}، دریافتی: {fmt(line['qty'])} {m.unit}).",
            )
        if not materials[item.material_id].is_active:
            raise AppError(422, "material_inactive", f"ماده «{materials[item.material_id].name}» غیرفعال است.")

    finance.assert_period_open(db, local_today())  # سند بدهیِ این دریافت در دورهٔ بسته ثبت نمی‌شود
    before = _po_snapshot(db, po)
    req = db.get(PurchaseRequest, po.request_id) if po.request_id else None
    moves, debt = [], 0
    for line in lines:
        item = items[line["item_id"]]
        move = inventory.receipt(
            db, actor, ip, item.material_id, line["qty"], item.unit_price,
            ref_type="purchase_order", ref_id=po.id, commit=False,
        )
        item.received_qty = item.received_qty + line["qty"]
        debt += _money(line["qty"], item.unit_price)
        moves.append({"move_id": move.id, "material_id": item.material_id, "qty": fmt(line["qty"])})
    db.flush()

    entry_id = None
    if debt > 0:
        entry = FinancialEntry(
            type="expense", amount=debt, entry_date=local_today(), status="draft",
            description=f"بدهی تأمین‌کننده بابت دریافت کالا از سفارش خرید شمارهٔ {po.id}",
            order_id=req.order_id if req else None, supplier_id=po.supplier_id, created_by=actor.id,
        )
        db.add(entry)
        db.flush()
        entry_id = entry.id
        audit.record(
            db, user_id=actor.id, action="finance.payable_from_receipt", entity="financial_entry", entity_id=entry.id,
            before=None, after=audit.snapshot(entry) | {"purchase_order_id": po.id}, ip=ip,
        )

    complete = all(i.received_qty == i.qty for i in items.values())
    if complete:
        require_transition(po.status, "received")
        po.status = "received"
        require_transition(po.status, "payable_recorded")  # بدهی همین الان ثبت شد
        po.status = "payable_recorded"
    elif po.status == "approved":
        require_transition(po.status, "partially_received")
        po.status = "partially_received"
    db.flush()
    db.refresh(po)
    audit.record(
        db, user_id=actor.id, action="purchase_order.receive", entity="purchase_order", entity_id=po.id,
        before=before, after=_po_snapshot(db, po) | {"moves": moves, "payable_entry_id": entry_id, "payable_amount": debt}, ip=ip,
    )
    _set_request_status(db, actor, ip, req, po.status)
    db.commit()
    return get_order(db, actor, po.id)
