"""انبار: دفتر حرکات (فقط‌افزودنی)، رزرو و هشدار — طبق بخش ۹ spec.

- موجودی = جمع حرکات؛ هرگز منفی نمی‌شود (کنترل در سرویس + تریگر دیتابیس).
- موجودی قابل‌استفاده برای یک سفارش = موجودی − رزروهای سفارش‌های دیگر.
- قبل از هر نوشتن، ردیف ماده قفل می‌شود (SELECT ... FOR UPDATE) تا دو درخواست هم‌زمان
  نتوانند یک موجودی را دوبار مصرف یا رزرو کنند. قفل‌ها به ترتیب شناسه گرفته می‌شود (بدون بن‌بست).
- حرکت‌ها هرگز حذف/ویرایش نمی‌شوند؛ اصلاح فقط با حرکت جدید است.
- توابع این ماژول commit نمی‌زنند مگر commit=True (پیش‌فرض برای عملیات مستقل)؛
  سرویس‌های سفارش commit را خودشان در انتهای تراکنش می‌زنند.
"""
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import Material, MaterialMove, MaterialReservation, ProductMove, ProductVariant, User
from app.services import audit
from app.services._crud import like_patterns

ZERO = Decimal("0")
QTY_STEP = Decimal("0.001")


def ceil3(value: Decimal) -> Decimal:
    """گرد کردن به بالا تا سه رقم اعشار (هیچ‌وقت کمتر از نیاز واقعی رزرو/حواله نمی‌شود)."""
    return value.quantize(QTY_STEP, rounding=ROUND_CEILING)


def fmt(value: Decimal) -> str:
    text = format(Decimal(value).normalize(), "f")
    return text


# ---------- خواندن ----------

def lock_materials(db: Session, material_ids) -> None:
    ids = sorted(set(material_ids))
    if ids:
        db.execute(select(Material.id).where(Material.id.in_(ids)).order_by(Material.id).with_for_update()).all()


def get_material(db: Session, material_id: int, *, must_be_active: bool = True) -> Material:
    material = db.get(Material, material_id)
    if material is None:
        raise AppError(422, "material_not_found", "ماده انتخاب‌شده وجود ندارد.")
    if must_be_active and not material.is_active:
        raise AppError(422, "material_inactive", "ماده انتخاب‌شده غیرفعال است.")
    return material


def stock_of(db: Session, material_id: int) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(MaterialMove.qty), 0)).where(MaterialMove.material_id == material_id))


def reserved_total(db: Session, material_id: int, exclude_order_id: int | None = None) -> Decimal:
    stmt = select(func.coalesce(func.sum(MaterialReservation.qty), 0)).where(MaterialReservation.material_id == material_id)
    if exclude_order_id is not None:
        stmt = stmt.where(MaterialReservation.order_id != exclude_order_id)
    return db.scalar(stmt)


def reservation_of(db: Session, order_id: int, material_id: int) -> MaterialReservation | None:
    return db.scalar(
        select(MaterialReservation).where(MaterialReservation.order_id == order_id, MaterialReservation.material_id == material_id)
    )


def issued_to_order(db: Session, order_id: int) -> dict[int, Decimal]:
    """خالص موادی که به سفارش حواله شده (حواله منهای برگشت) به تفکیک ماده."""
    rows = db.execute(
        select(MaterialMove.material_id, -func.sum(MaterialMove.qty))
        .where(MaterialMove.ref_type == "order", MaterialMove.ref_id == order_id, MaterialMove.type.in_(("issue", "return")))
        .group_by(MaterialMove.material_id)
    ).all()
    return {mid: qty for mid, qty in rows}


def available_for_order(db: Session, material_id: int, order_id: int | None) -> Decimal:
    """موجودی − رزرو سفارش‌های دیگر (رزرو خود سفارش مانع خودش نیست)."""
    return stock_of(db, material_id) - reserved_total(db, material_id, order_id)


# ---------- حرکت‌ها ----------

def _move(
    db: Session, actor: User, ip: str | None, material: Material, qty: Decimal, type_: str,
    *, ref_type: str | None, ref_id: int | None, unit_cost: int | None, action: str, extra: dict | None = None,
) -> MaterialMove:
    """درج یک حرکت + ممیزی. ماده باید قبلاً قفل شده باشد."""
    stock = stock_of(db, material.id)
    if stock + qty < 0:
        raise AppError(
            409, "insufficient_stock",
            f"موجودی ماده «{material.name}» کافی نیست (موجودی: {fmt(stock)} {material.unit}، درخواست: {fmt(-qty)} {material.unit}).",
        )
    move = MaterialMove(
        material_id=material.id, qty=qty, type=type_, ref_type=ref_type, ref_id=ref_id,
        unit_cost=unit_cost, created_by=actor.id,
    )
    db.add(move)
    db.flush()
    audit.record(
        db, user_id=actor.id, action=action, entity="material_move", entity_id=move.id,
        before=None, after=audit.snapshot(move) | {"stock_before": fmt(stock), "stock_after": fmt(stock + qty)} | (extra or {}), ip=ip,
    )
    return move


def set_reservation(db: Session, actor: User, order_id: int, material_id: int, qty: Decimal) -> None:
    row = reservation_of(db, order_id, material_id)
    if row is None:
        if qty > 0:
            db.add(MaterialReservation(order_id=order_id, material_id=material_id, qty=qty, created_by=actor.id))
    else:
        row.qty = qty
    db.flush()


def receipt(
    db: Session, actor: User, ip: str | None, material_id: int, qty: Decimal, unit_cost: int,
    *, ref_type: str | None = None, ref_id: int | None = None, commit: bool = True,
) -> MaterialMove:
    """رسید ماده به انبار (ورودی مثبت با قیمت واحد برای میانگین موزون)."""
    lock_materials(db, [material_id])
    material = get_material(db, material_id)
    move = _move(db, actor, ip, material, qty, "receipt", ref_type=ref_type, ref_id=ref_id, unit_cost=unit_cost, action="stock.receipt")
    if commit:
        db.commit()
    return move


def issue(
    db: Session, actor: User, ip: str | None, material_id: int, qty: Decimal, order_id: int,
    *, action: str = "stock.issue",
) -> MaterialMove:
    """حوالهٔ ماده به سفارش؛ از موجودیِ بدون رزرو دیگران + رزرو خود سفارش می‌تواند برداشت."""
    lock_materials(db, [material_id])
    material = get_material(db, material_id, must_be_active=False)
    free = available_for_order(db, material_id, order_id)
    if qty > free:
        raise AppError(
            409, "insufficient_stock",
            f"موجودی قابل‌استفادهٔ ماده «{material.name}» کافی نیست (قابل‌استفاده: {fmt(max(free, ZERO))} {material.unit}، درخواست: {fmt(qty)} {material.unit}).",
        )
    move = _move(db, actor, ip, material, -qty, "issue", ref_type="order", ref_id=order_id, unit_cost=None, action=action)
    row = reservation_of(db, order_id, material_id)
    if row is not None and row.qty > 0:
        row.qty = max(row.qty - qty, ZERO)
        db.flush()
    return move


def adjust(
    db: Session, actor: User, ip: str | None, material_id: int, qty: Decimal, reason: str, *, commit: bool = True,
) -> MaterialMove:
    """اصلاح دستی موجودی (حساس): فقط با حرکت جدید و ثبت علت؛ موجودی نباید منفی شود."""
    lock_materials(db, [material_id])
    material = get_material(db, material_id, must_be_active=False)
    stock = stock_of(db, material_id)
    if stock + qty < 0:
        raise AppError(409, "negative_stock", f"موجودی ماده «{material.name}» نمی‌تواند منفی شود (موجودی فعلی: {fmt(stock)} {material.unit}).")
    move = _move(db, actor, ip, material, qty, "adjust", ref_type="adjustment", ref_id=None, unit_cost=None, action="stock.adjust", extra={"reason": reason})
    if commit:
        db.commit()
    return move


def release_order(db: Session, actor: User, ip: str | None, order_id: int) -> dict:
    """هنگام لغو سفارش: رزروها آزاد و موادِ حواله‌شده با حرکت «برگشت» به انبار برمی‌گردد."""
    reservations = list(db.scalars(select(MaterialReservation).where(MaterialReservation.order_id == order_id, MaterialReservation.qty > 0)))
    issued = {mid: qty for mid, qty in issued_to_order(db, order_id).items() if qty > 0}
    lock_materials(db, [r.material_id for r in reservations] + list(issued))
    released = [{"material_id": r.material_id, "qty": str(r.qty)} for r in reservations]
    for r in reservations:
        r.qty = ZERO
    db.flush()
    returned = []
    for material_id, qty in sorted(issued.items()):
        material = get_material(db, material_id, must_be_active=False)
        _move(db, actor, ip, material, qty, "return", ref_type="order", ref_id=order_id, unit_cost=None, action="stock.return")
        returned.append({"material_id": material_id, "qty": str(qty)})
    return {"released": released, "returned": returned}


# ---------- گزارش: موجودی، حرکات، هشدار ----------

def list_stock(
    db: Session, *, q: str | None, below_min: bool, is_active: bool | None, limit: int, offset: int
) -> tuple[list[dict], int]:
    stock_sq = (
        select(MaterialMove.material_id.label("mid"), func.sum(MaterialMove.qty).label("stock"))
        .group_by(MaterialMove.material_id).subquery()
    )
    res_sq = (
        select(MaterialReservation.material_id.label("mid"), func.sum(MaterialReservation.qty).label("reserved"))
        .group_by(MaterialReservation.material_id).subquery()
    )
    stock_col = func.coalesce(stock_sq.c.stock, 0)
    reserved_col = func.coalesce(res_sq.c.reserved, 0)
    conditions = []
    if q and q.strip():
        conditions.append(or_(*[Material.name.ilike(p, escape="\\") for p in like_patterns(q)]))
    if is_active is not None:
        conditions.append(Material.is_active.is_(is_active))
    if below_min:
        conditions.append(stock_col < Material.min_stock)
    base = (
        select(Material, stock_col, reserved_col)
        .outerjoin(stock_sq, stock_sq.c.mid == Material.id)
        .outerjoin(res_sq, res_sq.c.mid == Material.id)
        .where(*conditions)
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.execute(base.order_by(Material.name, Material.id).limit(limit).offset(offset)).all()
    return [
        {
            "material_id": m.id, "name": m.name, "unit": m.unit, "min_stock": m.min_stock, "is_active": m.is_active,
            "stock": stock, "reserved": reserved, "available": max(stock - reserved, ZERO),
            "below_min": stock < m.min_stock,
        }
        for m, stock, reserved in rows
    ], total


def list_moves(db: Session, material_id: int, *, limit: int, offset: int) -> tuple[list[dict], int]:
    if db.get(Material, material_id) is None:
        raise AppError(404, "material_not_found", "ماده اولیه پیدا نشد.")
    balance = func.sum(MaterialMove.qty).over(partition_by=MaterialMove.material_id, order_by=MaterialMove.id).label("balance_after")
    sub = (
        select(MaterialMove, balance, User.full_name.label("by_name"), User.username.label("by_username"))
        .outerjoin(User, User.id == MaterialMove.created_by)
        .where(MaterialMove.material_id == material_id)
        .subquery()
    )
    total = db.scalar(select(func.count()).select_from(MaterialMove).where(MaterialMove.material_id == material_id)) or 0
    rows = db.execute(select(sub).order_by(sub.c.id.desc()).limit(limit).offset(offset)).mappings().all()
    return [
        {
            "id": r["id"], "material_id": r["material_id"], "type": r["type"], "qty": r["qty"],
            "balance_after": r["balance_after"], "ref_type": r["ref_type"], "ref_id": r["ref_id"],
            "unit_cost": r["unit_cost"], "created_at": r["created_at"],
            "created_by_name": r["by_name"] or r["by_username"],
        }
        for r in rows
    ], total


def move_view(db: Session, move: MaterialMove) -> dict:
    return {
        "id": move.id, "material_id": move.material_id, "type": move.type, "qty": move.qty,
        "balance_after": stock_of(db, move.material_id), "ref_type": move.ref_type, "ref_id": move.ref_id,
        "unit_cost": move.unit_cost, "created_at": move.created_at, "created_by_name": None,
    }


# ---------- موجودی محصول نهایی (دفتر product_moves؛ ثبت‌کنندگان: تولید و تحویل در مراحل بعد) ----------

def product_stock(db: Session, variant_id: int) -> int:
    return db.scalar(select(func.coalesce(func.sum(ProductMove.qty), 0)).where(ProductMove.variant_id == variant_id))


def record_product_move(
    db: Session, actor: User, ip: str | None, variant_id: int, qty: int, type_: str,
    *, ref_type: str | None = None, ref_id: int | None = None,
) -> ProductMove:
    """حرکت محصول نهایی؛ موجودی منفی رد می‌شود. commit با صدازننده است."""
    variant = db.execute(select(ProductVariant).where(ProductVariant.id == variant_id).with_for_update()).scalar_one_or_none()
    if variant is None:
        raise AppError(422, "variant_not_found", "نوع محصول انتخاب‌شده وجود ندارد.")
    stock = product_stock(db, variant_id)
    if stock + qty < 0:
        raise AppError(409, "insufficient_stock", f"موجودی محصول «{variant.sku}» کافی نیست (موجودی: {stock}، درخواست: {-qty}).")
    move = ProductMove(variant_id=variant_id, qty=qty, type=type_, ref_type=ref_type, ref_id=ref_id, created_by=actor.id)
    db.add(move)
    db.flush()
    audit.record(
        db, user_id=actor.id, action=f"product_stock.{type_}", entity="product_move", entity_id=move.id,
        before=None, after=audit.snapshot(move) | {"stock_before": stock, "stock_after": stock + qty}, ip=ip,
    )
    return move
