"""سفارش و ماشین وضعیت (بخش‌های ۶ و ۷ spec).

همه انتقال‌های وضعیت فقط از مسیر _move() می‌گذرند تا انتقال غیرمجاز همیشه رد شود و هر انتقال
(با داده قبل/بعد) در audit_log ثبت شود. سرویس‌های مراحل بعد (مواد، خرید، تولید، تحویل) هم از
change_status() استفاده می‌کنند.
"""
from datetime import date, datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.text import normalize_digits
from app.models import Customer, Order, OrderItem, Product, ProductVariant, User
from app.models.orders import ORDER_STATUSES
from app.services import audit
from app.services import inventory, order_money
from app.services import auth as auth_service
from app.services._crud import like_patterns

STATUS_LABELS = {
    "draft": "پیش‌نویس",
    "pending_approval": "در انتظار تأیید",
    "approved": "تأییدشده",
    "materials_check": "بررسی مواد",
    "waiting_purchase": "در انتظار خرید",
    "materials_allocated": "مواد تخصیص‌یافته",
    "in_production": "در حال تولید",
    "qc": "کنترل کیفیت",
    "rework": "دوباره‌کاری",
    "ready": "آماده تحویل",
    "delivered": "تحویل‌شده",
    "closed": "بسته‌شده",
    "cancelled": "لغوشده",
}

# ماشین وضعیت: وضعیت فعلی → وضعیت‌های مجاز بعدی
TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"pending_approval", "cancelled"}),
    "pending_approval": frozenset({"approved", "cancelled"}),
    "approved": frozenset({"materials_check", "cancelled"}),
    "materials_check": frozenset({"waiting_purchase", "materials_allocated", "cancelled"}),
    "waiting_purchase": frozenset({"materials_allocated", "cancelled"}),
    "materials_allocated": frozenset({"in_production", "cancelled"}),
    "in_production": frozenset({"qc"}),
    "qc": frozenset({"rework", "ready"}),
    "rework": frozenset({"in_production"}),
    "ready": frozenset({"delivered"}),
    "delivered": frozenset({"closed"}),
    "closed": frozenset(),
    "cancelled": frozenset(),
}
assert set(TRANSITIONS) == set(ORDER_STATUSES)

# بررسی/رزرو مواد (مجوز order:allocate) و حواله (مجوز stock:issue)
MATERIAL_CHECK_STATUSES = frozenset({"approved", "materials_check", "waiting_purchase"})
ALLOCATE_STATUSES = frozenset({"materials_check", "waiting_purchase"})

# لغو فقط قبل از in_production
CANCELLABLE = frozenset(s for s, nxt in TRANSITIONS.items() if "cancelled" in nxt)


def next_statuses(status: str) -> list[str]:
    return sorted(TRANSITIONS.get(status, ()), key=ORDER_STATUSES.index)


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _check_due_date(due: date) -> None:
    if due < _today():
        raise AppError(422, "due_date_past", "موعد تحویل نمی‌تواند در گذشته باشد.")


# ---------- خواندن ----------

def _load(db: Session, order_id: int, lock: bool = False) -> Order:
    stmt = select(Order).where(Order.id == order_id)
    if lock:
        stmt = stmt.with_for_update()
    order = db.scalar(stmt)
    if order is None:
        raise AppError(404, "order_not_found", "سفارش پیدا نشد.")
    return order


def _items(db: Session, order_id: int) -> list[OrderItem]:
    return list(db.scalars(select(OrderItem).where(OrderItem.order_id == order_id).order_by(OrderItem.id)))


def _snapshot(db: Session, order: Order) -> dict:
    return audit.snapshot(order) | {"items": [audit.snapshot(i) for i in _items(db, order.id)]}


def _recalc_total(order: Order, items: list[OrderItem]) -> None:
    order.total_price = sum(i.qty * i.unit_price for i in items)


def available_actions(db: Session, user: User, order: Order) -> list[str]:
    """فقط عملیاتی که هم در این وضعیت مجاز است و هم کاربر مجوزش را دارد."""
    can = lambda code: auth_service.has_permission(db, user, code)  # noqa: E731
    actions: list[str] = []
    if order.status == "draft" and can("order:update"):
        actions += ["edit", "submit"]
    if order.status == "pending_approval" and can("price.approve"):
        actions.append("approve")
    if order.status in MATERIAL_CHECK_STATUSES and can("order:allocate"):
        actions.append("check_materials")
    if order.status in ALLOCATE_STATUSES and can("stock:issue"):
        actions.append("allocate")
    if order.status == "waiting_purchase" and can("purchase:request"):
        actions.append("request_purchase")
    if order.status == "materials_allocated" and can("production:log"):
        actions.append("start_production")
    if order.status == "ready" and can("order:deliver"):
        actions.append("deliver")
    if order.status == "delivered":
        balance = order_money.delivered_amount(db, order.id) - order_money.received_amount(db, order.id)
        if balance > 0 and can("finance:entry"):
            actions.append("record_payment")
        if balance <= 0 and can("order:deliver"):
            actions.append("close")
    if order.status in CANCELLABLE and can("order:cancel"):
        actions.append("cancel")
    return actions


def _money(db: Session, order: Order) -> dict:
    if order.status not in ("delivered", "closed"):
        return {"delivered_amount": None, "received_amount": None, "balance": None}
    delivered = order_money.delivered_amount(db, order.id)
    received = order_money.received_amount(db, order.id)
    return {"delivered_amount": delivered, "received_amount": received, "balance": delivered - received}


def get_order(db: Session, user: User, order_id: int) -> dict:
    order = _load(db, order_id)
    customer = db.get(Customer, order.customer_id)
    rows = db.execute(
        select(OrderItem, ProductVariant, Product)
        .join(ProductVariant, ProductVariant.id == OrderItem.variant_id)
        .join(Product, Product.id == ProductVariant.product_id)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.id)
    ).all()
    return {
        "id": order.id,
        "customer_id": order.customer_id,
        "customer_name": customer.name,
        "status": order.status,
        "due_date": order.due_date,
        "total_price": order.total_price,
        "price_approved_by": order.price_approved_by,
        "price_approved_at": order.price_approved_at,
        "note": order.note,
        "created_at": order.created_at,
        "created_by": order.created_by,
        "items": [
            {
                "id": i.id, "variant_id": v.id, "product_id": p.id, "product_name": p.name,
                "sku": v.sku, "size": v.size, "color": v.color, "qty": i.qty,
                "unit_price": i.unit_price, "line_total": i.qty * i.unit_price,
            }
            for i, v, p in rows
        ],
        "delivered_at": order.delivered_at,
        "to_deliver": order_money.to_deliver(db, order.id) if order.status == "ready" else [],
        **_money(db, order),
        "actions": available_actions(db, user, order),
        "next_statuses": next_statuses(order.status),
    }


def list_orders(
    db: Session, *, status: str | None, customer_id: int | None, q: str | None, limit: int, offset: int
) -> tuple[list[dict], int]:
    conditions = []
    if status:
        conditions.append(Order.status == status)
    if customer_id is not None:
        conditions.append(Order.customer_id == customer_id)
    if q and q.strip():
        text = normalize_digits(q.strip())
        match = [Customer.name.ilike(p, escape="\\") for p in like_patterns(q)]
        if text.isdigit():
            match.append(Order.id == int(text))
        conditions.append(or_(*match))
    base = select(Order).join(Customer, Customer.id == Order.customer_id).where(*conditions)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    count_sq = (
        select(func.count()).where(OrderItem.order_id == Order.id).correlate(Order).scalar_subquery()
    )
    rows = db.execute(
        select(Order, Customer.name, count_sq)
        .join(Customer, Customer.id == Order.customer_id)
        .where(*conditions)
        .order_by(Order.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return [
        {
            "id": o.id, "customer_id": o.customer_id, "customer_name": name, "status": o.status,
            "due_date": o.due_date, "total_price": o.total_price, "items_count": n, "created_at": o.created_at,
        }
        for o, name, n in rows
    ], total


# ---------- اعتبارسنجی ----------

def _check_customer(db: Session, customer_id: int) -> None:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise AppError(422, "customer_not_found", "مشتری انتخاب‌شده وجود ندارد.")
    if not customer.is_active:
        raise AppError(422, "customer_inactive", "مشتری انتخاب‌شده غیرفعال است.")


def _check_items(db: Session, items: list[dict]) -> None:
    seen: set[int] = set()
    for item in items:
        vid = item["variant_id"]
        if vid in seen:
            raise AppError(422, "duplicate_variant", "یک نوع محصول فقط یک‌بار در سفارش می‌آید؛ تعداد را در همان ردیف وارد کنید.")
        seen.add(vid)
        variant = db.get(ProductVariant, vid)
        if variant is None:
            raise AppError(422, "variant_not_found", "نوع محصول انتخاب‌شده وجود ندارد.")
        if not variant.is_active or not db.get(Product, variant.product_id).is_active:
            raise AppError(422, "variant_inactive", f"نوع محصول «{variant.sku}» یا محصول آن غیرفعال است.")


def _add_items(db: Session, actor: User, order: Order, items: list[dict]) -> list[OrderItem]:
    rows = [OrderItem(order_id=order.id, created_by=actor.id, **i) for i in items]
    db.add_all(rows)
    db.flush()
    return rows


# ---------- انتقال وضعیت ----------

def _require_transition(order: Order, to: str) -> None:
    if to not in TRANSITIONS.get(order.status, frozenset()):
        raise AppError(
            409, "invalid_transition",
            f"انتقال سفارش از «{STATUS_LABELS[order.status]}» به «{STATUS_LABELS[to]}» مجاز نیست.",
        )


def _finish(
    db: Session, actor: User, ip: str | None, order: Order, action: str, before: dict, extra: dict | None = None,
    commit: bool = True,
) -> None:
    db.flush()
    db.refresh(order)
    after = _snapshot(db, order) | (extra or {})
    audit.record(db, user_id=actor.id, action=action, entity="order", entity_id=order.id, before=before, after=after, ip=ip)
    if commit:
        db.commit()


def change_status(db: Session, actor: User, ip: str | None, order_id: int, to: str, action: str, extra: dict | None = None) -> Order:
    """انتقال وضعیت با کنترل ماشین وضعیت و ثبت ممیزی؛ برای استفاده سرویس‌های مراحل بعد."""
    order = _load(db, order_id, lock=True)
    _require_transition(order, to)
    before = _snapshot(db, order)
    order.status = to
    _finish(db, actor, ip, order, action, before, extra)
    return order


# ---------- عملیات ----------

def create_order(db: Session, actor: User, ip: str | None, data: dict) -> dict:
    order = create_order_record(db, actor, ip, data)
    db.commit()
    return get_order(db, actor, order.id)


def create_order_record(db: Session, actor: User, ip: str | None, data: dict) -> Order:
    """ساخت سفارش و ممیزی بدون commit؛ برای عملیاتی که باید در همان تراکنش ادامه دهند (مثل تبدیل پیش‌فاکتور)."""
    _check_customer(db, data["customer_id"])
    _check_due_date(data["due_date"])
    _check_items(db, data["items"])
    order = Order(customer_id=data["customer_id"], due_date=data["due_date"], note=data.get("note"), status="draft", created_by=actor.id)
    db.add(order)
    db.flush()
    items = _add_items(db, actor, order, data["items"])
    _recalc_total(order, items)
    db.flush()
    audit.record(
        db, user_id=actor.id, action="order.create", entity="order", entity_id=order.id,
        before=None, after=_snapshot(db, order), ip=ip,
    )
    return order


def update_order(db: Session, actor: User, ip: str | None, order_id: int, changes: dict) -> dict:
    order = _load(db, order_id, lock=True)
    if order.status != "draft":
        raise AppError(409, "order_not_editable", "فقط سفارش در وضعیت پیش‌نویس قابل ویرایش است.")
    for key in ("customer_id", "due_date", "items"):
        if key in changes and changes[key] is None:
            raise AppError(422, "validation_error", "مقدار این فیلد نمی‌تواند خالی باشد.")
    if "customer_id" in changes:
        _check_customer(db, changes["customer_id"])
    if "due_date" in changes:
        _check_due_date(changes["due_date"])
    if "items" in changes:
        _check_items(db, changes["items"])

    before = _snapshot(db, order)
    if "customer_id" in changes:
        order.customer_id = changes["customer_id"]
    if "due_date" in changes:
        order.due_date = changes["due_date"]
    if "note" in changes:
        order.note = changes["note"]
    if "items" in changes:
        current = [(i.variant_id, i.qty, i.unit_price) for i in _items(db, order.id)]
        wanted = [(i["variant_id"], i["qty"], i["unit_price"]) for i in changes["items"]]
        if current != wanted:
            # سفارش هنوز پیش‌نویس است؛ اقلام قبلی در before ممیزی می‌مانند
            for old in _items(db, order.id):
                db.delete(old)
            db.flush()
            _recalc_total(order, _add_items(db, actor, order, changes["items"]))
    db.flush()
    db.refresh(order)
    after = _snapshot(db, order)
    if _comparable(before) == _comparable(after):
        return get_order(db, actor, order.id)  # تغییری نبوده؛ چیزی ثبت نمی‌شود
    audit.record(db, user_id=actor.id, action="order.update", entity="order", entity_id=order.id, before=before, after=after, ip=ip)
    db.commit()
    return get_order(db, actor, order.id)


def _comparable(snap: dict) -> dict:
    """برای تشخیص «بدون تغییر»: زمان به‌روزرسانی و شناسه اقلام نادیده گرفته می‌شود."""
    out = {k: v for k, v in snap.items() if k not in ("updated_at", "items")}
    out["items"] = [(i["variant_id"], i["qty"], i["unit_price"]) for i in snap["items"]]
    return out


def submit_order(db: Session, actor: User, ip: str | None, order_id: int) -> dict:
    order = _load(db, order_id, lock=True)
    _require_transition(order, "pending_approval")
    items = _items(db, order.id)
    if not items or order.due_date is None or any(i.unit_price <= 0 or i.qty <= 0 for i in items):
        raise AppError(422, "order_incomplete", "برای ارسال، سفارش باید موعد تحویل و حداقل یک قلم با تعداد و قیمت معتبر داشته باشد.")
    change_status(db, actor, ip, order_id, "pending_approval", "order.submit")
    return get_order(db, actor, order_id)


def approve_order(db: Session, actor: User, ip: str | None, order_id: int, data: dict) -> dict:
    """تأیید قیمت/تخفیف/موعد (price.approve). اصلاح قیمت اقلام همان اعمال تخفیف است."""
    order = _load(db, order_id, lock=True)
    _require_transition(order, "approved")
    items = _items(db, order.id)
    by_id = {i.id: i for i in items}
    new_prices = data.get("items") or []
    for p in new_prices:
        if p["item_id"] not in by_id:
            raise AppError(422, "item_not_found", "قلم انتخاب‌شده متعلق به این سفارش نیست.")
    if data.get("due_date") is not None:
        _check_due_date(data["due_date"])

    before = _snapshot(db, order)
    for p in new_prices:
        by_id[p["item_id"]].unit_price = p["unit_price"]
    if data.get("due_date") is not None:
        order.due_date = data["due_date"]
    db.flush()
    _recalc_total(order, items)
    order.status = "approved"
    order.price_approved_by = actor.id
    order.price_approved_at = datetime.now(timezone.utc)
    _finish(db, actor, ip, order, "order.approve", before)
    return get_order(db, actor, order.id)


def cancel_order(db: Session, actor: User, ip: str | None, order_id: int, reason: str) -> dict:
    """لغو فقط قبل از in_production؛ مجوز order:cancel فقط در اختیار manager/admin است.

    رزروهای مواد آزاد می‌شود و موادِ حواله‌شده با حرکت «برگشت» به انبار برمی‌گردد (همه در یک تراکنش).
    """
    order = _load(db, order_id, lock=True)
    _require_transition(order, "cancelled")
    before = _snapshot(db, order)
    stock_effect = inventory.release_order(db, actor, ip, order.id)
    order.status = "cancelled"
    extra = {"reason": reason}
    if stock_effect["released"] or stock_effect["returned"]:
        extra["stock"] = stock_effect
    _finish(db, actor, ip, order, "order.cancel", before, extra)
    return get_order(db, actor, order_id)


# نام‌های عمومی برای سرویس‌های مرتبط (برنامه‌ریزی مواد، خرید، تولید، تحویل)
load_order = _load
order_snapshot = _snapshot
finish_change = _finish
require_transition = _require_transition
