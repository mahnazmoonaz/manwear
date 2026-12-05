"""نیاز مواد سفارش، رزرو و حواله (بخش‌های ۷ و ۹ spec).

  نیاز هر ماده = Σ (تعداد × مصرف واحد × (1 + درصد ضایعات)) روی اقلام سفارش، گردشده به بالا تا ۳ رقم اعشار.

جریان: approved ─(محاسبه و بررسی)→ materials_check ─┬ کافی: رزرو مواد ─(حواله)→ materials_allocated
                                                     └ ناکافی: waiting_purchase ─(پس از دریافت خرید، دوباره بررسی)→ ...
"""
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import BomItem, Material, OrderItem, Product, ProductVariant, User
from app.services import inventory
from app.services import orders as orders_service
from app.services.inventory import ZERO, ceil3, fmt

ISSUE_STATUSES = frozenset({"materials_check", "waiting_purchase", "materials_allocated", "in_production", "rework"})


def required_by_material(db: Session, order_id: int) -> dict[int, Decimal]:
    """نیاز هر ماده برای کل سفارش؛ اگر محصولی BOM نداشته باشد خطا می‌دهد."""
    missing = db.scalars(
        select(Product.name)
        .join(ProductVariant, ProductVariant.product_id == Product.id)
        .join(OrderItem, OrderItem.variant_id == ProductVariant.id)
        .where(OrderItem.order_id == order_id, ~exists(select(BomItem.id).where(BomItem.product_id == Product.id)))
        .distinct()
    ).all()
    if missing:
        raise AppError(422, "bom_missing", f"برای محصول «{'، '.join(sorted(missing))}» هنوز BOM تعریف نشده است.")
    rows = db.execute(
        select(OrderItem.qty, BomItem.material_id, BomItem.qty_per_unit, BomItem.waste_percent)
        .join(ProductVariant, ProductVariant.id == OrderItem.variant_id)
        .join(BomItem, BomItem.product_id == ProductVariant.product_id)
        .where(OrderItem.order_id == order_id)
    ).all()
    totals: dict[int, Decimal] = defaultdict(Decimal)
    for qty, material_id, per_unit, waste in rows:
        totals[material_id] += Decimal(qty) * per_unit * (Decimal(100) + waste) / Decimal(100)
    return {material_id: ceil3(total) for material_id, total in totals.items()}


def _lines(db: Session, order_id: int) -> list[dict]:
    required = required_by_material(db, order_id)
    issued = inventory.issued_to_order(db, order_id)
    materials = {m.id: m for m in db.scalars(select(Material).where(Material.id.in_(required)))}
    lines = []
    for material_id in sorted(required, key=lambda i: (materials[i].name, i)):
        m = materials[material_id]
        remaining = max(required[material_id] - issued.get(material_id, ZERO), ZERO)
        stock = inventory.stock_of(db, material_id)
        others = inventory.reserved_total(db, material_id, exclude_order_id=order_id)
        available = max(stock - others, ZERO)
        lines.append({
            "material_id": material_id, "material_name": m.name, "unit": m.unit,
            "required": required[material_id], "issued": issued.get(material_id, ZERO), "remaining": remaining,
            "stock": stock, "reserved_by_others": others, "available": available,
            "shortfall": max(remaining - available, ZERO),
        })
    return lines


def _view(db: Session, order, lines: list[dict]) -> dict:
    reserved = any(
        (r := inventory.reservation_of(db, order.id, line["material_id"])) is not None and r.qty > 0 for line in lines
    )
    return {
        "order_id": order.id, "status": order.status,
        "sufficient": all(line["shortfall"] == 0 for line in lines),
        "has_reservation": reserved, "lines": lines,
    }


def _audit_lines(lines: list[dict]) -> list[dict]:
    return [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in line.items()} for line in lines]


def preview_needs(db: Session, order_id: int) -> dict:
    """فقط محاسبه (بدون هیچ تغییری): نیاز، موجودی، رزرو دیگران و کسری هر ماده."""
    order = orders_service.load_order(db, order_id)
    return _view(db, order, _lines(db, order_id))


def check_materials(db: Session, actor: User, ip: str | None, order_id: int) -> dict:
    """محاسبه نیاز + بررسی کفایت با احتساب رزروها. کافی: رزرو می‌شود؛ ناکافی: «در انتظار خرید»."""
    order = orders_service.load_order(db, order_id, lock=True)
    if order.status not in orders_service.MATERIAL_CHECK_STATUSES:
        raise AppError(
            409, "invalid_transition",
            f"بررسی مواد برای سفارش در وضعیت «{orders_service.STATUS_LABELS[order.status]}» مجاز نیست.",
        )
    inventory.lock_materials(db, required_by_material(db, order_id))
    lines = _lines(db, order_id)
    sufficient = all(line["shortfall"] == 0 for line in lines)

    before = orders_service.order_snapshot(db, order)
    for line in lines:
        # همه یا هیچ: فقط وقتی کل سفارش پوشش داده شود رزرو می‌ماند
        inventory.set_reservation(db, actor, order.id, line["material_id"], line["remaining"] if sufficient else ZERO)
    if order.status == "approved":
        orders_service.require_transition(order, "materials_check")
        order.status = "materials_check"
    if not sufficient and order.status == "materials_check":
        orders_service.require_transition(order, "waiting_purchase")
        order.status = "waiting_purchase"
    orders_service.finish_change(
        db, actor, ip, order, "order.material_check", before,
        {"sufficient": sufficient, "needs": _audit_lines(lines)},
    )
    return _view(db, order, _lines(db, order_id))


def allocate(db: Session, actor: User, ip: str | None, order_id: int) -> dict:
    """حواله: موادِ باقی‌ماندهٔ سفارش از انبار خارج می‌شود (حرکت issue) و سفارش materials_allocated می‌شود."""
    order = orders_service.load_order(db, order_id, lock=True)
    if order.status == "approved":
        raise AppError(409, "materials_not_checked", "ابتدا نیاز مواد را محاسبه و بررسی کنید.")
    orders_service.require_transition(order, "materials_allocated")
    inventory.lock_materials(db, required_by_material(db, order_id))
    lines = _lines(db, order_id)
    short = [line for line in lines if line["shortfall"] > 0]
    if short:
        detail = "، ".join(f"«{line['material_name']}» (کمبود {fmt(line['shortfall'])} {line['unit']})" for line in short)
        raise AppError(409, "insufficient_stock", f"موجودی کافی نیست: {detail}")

    before = orders_service.order_snapshot(db, order)
    issued = []
    for line in lines:
        if line["remaining"] > 0:
            move = inventory.issue(db, actor, ip, line["material_id"], line["remaining"], order.id, action="stock.issue")
            issued.append({"move_id": move.id, "material_id": line["material_id"], "qty": str(line["remaining"])})
        inventory.set_reservation(db, actor, order.id, line["material_id"], ZERO)
    order.status = "materials_allocated"
    orders_service.finish_change(db, actor, ip, order, "order.allocate", before, {"issued": issued})
    return _view(db, order, _lines(db, order_id))


def issue_materials(db: Session, actor: User, ip: str | None, order_id: int, items: list[dict]) -> list[dict]:
    """حوالهٔ دستی (POST /stock/issue): مقدار مشخصی از موادِ انتخابی به یک سفارش."""
    material_ids = [i["material_id"] for i in items]
    if len(set(material_ids)) != len(material_ids):
        raise AppError(422, "duplicate_material", "یک ماده فقط یک‌بار در حواله می‌آید.")
    order = orders_service.load_order(db, order_id, lock=True)
    if order.status not in ISSUE_STATUSES:
        raise AppError(
            409, "invalid_transition",
            f"حواله مواد برای سفارش در وضعیت «{orders_service.STATUS_LABELS[order.status]}» مجاز نیست.",
        )
    inventory.lock_materials(db, material_ids)
    for item in items:  # همه کنترل‌ها قبل از اولین نوشتن
        material = inventory.get_material(db, item["material_id"], must_be_active=False)
        free = inventory.available_for_order(db, material.id, order.id)
        if item["qty"] > free:
            raise AppError(
                409, "insufficient_stock",
                f"موجودی قابل‌استفادهٔ ماده «{material.name}» کافی نیست (قابل‌استفاده: {fmt(max(free, ZERO))} {material.unit}، درخواست: {fmt(item['qty'])} {material.unit}).",
            )
    moves = [inventory.issue(db, actor, ip, i["material_id"], i["qty"], order.id) for i in items]
    db.commit()
    return [inventory.move_view(db, m) for m in moves]


# نام عمومی برای سرویس خرید (ساخت درخواست خرید از کسری)
material_lines = _lines
