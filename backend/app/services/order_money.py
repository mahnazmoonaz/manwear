"""مبلغ تحویل‌شده و دریافتی هر سفارش (بدون وابستگی به سرویس سفارش).

- تحویل‌شده = جمع (تعداد خروج محصول از انبار × قیمت واحد همان قلم)؛ اگر کمتر از سفارش تحویل شود، مبلغ بر همان اساس است.
- دریافتی = جمع سندهای «دریافت» (receipt) مرتبط با سفارش که باطل نشده‌اند.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import FinancialEntry, OrderItem, Product, ProductionRun, ProductMove, ProductVariant


def received_amount(db: Session, order_id: int) -> int:
    return int(db.scalar(
        select(func.coalesce(func.sum(FinancialEntry.amount), 0)).where(
            FinancialEntry.order_id == order_id, FinancialEntry.type == "receipt", FinancialEntry.status != "void"
        )
    ))


def _delivered_by_variant(db: Session, order_id: int) -> dict[int, int]:
    rows = db.execute(
        select(ProductMove.variant_id, -func.sum(ProductMove.qty))
        .where(ProductMove.ref_type == "order", ProductMove.ref_id == order_id, ProductMove.type == "delivery")
        .group_by(ProductMove.variant_id)
    ).all()
    return {vid: int(q) for vid, q in rows}


def _ordered(db: Session, order_id: int) -> dict[int, int]:
    return {vid: qty for vid, qty in db.execute(select(OrderItem.variant_id, OrderItem.qty).where(OrderItem.order_id == order_id))}


def _prices(db: Session, order_id: int) -> dict[int, int]:
    return {vid: price for vid, price in db.execute(select(OrderItem.variant_id, OrderItem.unit_price).where(OrderItem.order_id == order_id))}


def delivered_amount(db: Session, order_id: int) -> int:
    prices = _prices(db, order_id)
    return sum(qty * prices.get(vid, 0) for vid, qty in _delivered_by_variant(db, order_id).items())


def to_deliver(db: Session, order_id: int) -> list[dict]:
    """محصولِ آمادهٔ تحویل: ورودی انبار محصول از تولید این سفارش منهای تحویل‌شده، به تفکیک نوع."""
    produced = {
        vid: int(q)
        for vid, q in db.execute(
            select(ProductMove.variant_id, func.sum(ProductMove.qty))
            .join(ProductionRun, ProductionRun.id == ProductMove.ref_id)
            .where(ProductMove.ref_type == "production_run", ProductMove.type == "production_in", ProductionRun.order_id == order_id)
            .group_by(ProductMove.variant_id)
        )
    }
    delivered = _delivered_by_variant(db, order_id)
    prices = _prices(db, order_id)
    ordered = _ordered(db, order_id)
    lines = []
    for vid in sorted(produced):
        qty = produced[vid] - delivered.get(vid, 0)
        if qty <= 0:
            continue
        variant = db.get(ProductVariant, vid)
        lines.append({
            "variant_id": vid, "product_name": db.get(Product, variant.product_id).name, "sku": variant.sku,
            "size": variant.size, "color": variant.color, "qty": qty, "ordered_qty": ordered.get(vid, 0),
            "unit_price": prices.get(vid, 0), "amount": qty * prices.get(vid, 0),
        })
    return lines
