"""تحویل سفارش، دریافت وجه و بستن سفارش (بخش ۷ spec، گام ۸).

  ready ─تحویل→ delivered (خروج محصول از انبار محصول + ثبت دریافت وجه) ─بستن (تسویه کامل)→ closed

- تحویل همهٔ محصولِ تولیدشده برای سفارش را از انبار خارج می‌کند (حرکت delivery)؛ اگر کمتر از سفارش تولید شده باشد،
  مبلغ بر اساس تعداد تحویل‌شده محاسبه می‌شود.
- دریافت وجه فعلاً یک رکورد ساده است: financial_entries با نوع receipt و وضعیت draft (تأیید در مرحلهٔ مالی).
- بستن فقط وقتی ممکن است که مبلغ دریافتی به مبلغ تحویل‌شده برسد.
"""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.timeutil import local_today
from app.models import FinancialEntry, User
from app.services import audit, costing, finance, inventory, order_money
from app.services import auth as auth_service
from app.services import orders as orders_service


def _receipt(db: Session, actor: User, ip: str | None, order, amount: int, note: str | None) -> FinancialEntry:
    entry = FinancialEntry(
        type="receipt", amount=amount, entry_date=local_today(), status="draft",
        description=note or f"دریافت وجه بابت سفارش شمارهٔ {order.id}",
        order_id=order.id, customer_id=order.customer_id, created_by=actor.id,
    )
    db.add(entry)
    db.flush()
    audit.record(
        db, user_id=actor.id, action="finance.receipt_from_order", entity="financial_entry", entity_id=entry.id,
        before=None, after=audit.snapshot(entry), ip=ip,
    )
    return entry


def _sale(db: Session, actor: User, ip: str | None, order, amount: int) -> FinancialEntry:
    """سند فروشِ همین تحویل (پیش‌نویس تا تأیید مالی): بدهکار شدن مشتری به‌اندازهٔ مبلغ تحویل‌شده."""
    entry = FinancialEntry(
        type="income", amount=amount, entry_date=local_today(), status="draft",
        description=f"فروش سفارش شمارهٔ {order.id} (تحویل)", order_id=order.id, customer_id=order.customer_id, created_by=actor.id,
    )
    db.add(entry)
    db.flush()
    audit.record(
        db, user_id=actor.id, action="finance.sale_from_delivery", entity="financial_entry", entity_id=entry.id,
        before=None, after=audit.snapshot(entry), ip=ip,
    )
    return entry


def _require_entry_permission(db: Session, actor: User) -> None:
    if not auth_service.has_permission(db, actor, "finance:entry"):
        raise AppError(403, "forbidden", "شما اجازه ثبت دریافت وجه را ندارید.")


def deliver(db: Session, actor: User, ip: str | None, order_id: int, received: int, note: str | None) -> dict:
    order = orders_service.load_order(db, order_id, lock=True)
    orders_service.require_transition(order, "delivered")
    lines = order_money.to_deliver(db, order_id)
    if not lines:
        raise AppError(409, "nothing_to_deliver", "محصول آماده‌ای برای تحویل این سفارش در انبار نیست.")
    amount = sum(line["amount"] for line in lines)
    if received > amount:
        raise AppError(422, "overpayment", f"مبلغ دریافتی ({received}) از مبلغ تحویل‌شده ({amount}) بیشتر است.")
    if received > 0:
        _require_entry_permission(db, actor)
    finance.assert_period_open(db, local_today())  # سندهای مالی این تحویل در دورهٔ بسته ثبت نمی‌شوند

    before = orders_service.order_snapshot(db, order)
    sale = _sale(db, actor, ip, order, amount)
    for line in lines:
        inventory.record_product_move(db, actor, ip, line["variant_id"], -line["qty"], "delivery", ref_type="order", ref_id=order.id)
    entry = _receipt(db, actor, ip, order, received, note) if received > 0 else None
    order.status = "delivered"
    order.delivered_at = datetime.now(timezone.utc)
    db.flush()
    costing.freeze(db, actor, ip, order.id)  # بهای تمام‌شده در لحظهٔ تحویل ثابت می‌شود
    orders_service.finish_change(
        db, actor, ip, order, "order.deliver", before,
        {"delivered": [{k: line[k] for k in ("variant_id", "qty", "unit_price")} for line in lines],
         "delivered_amount": amount, "received_amount": received, "sale_entry_id": sale.id,
         "receipt_entry_id": entry.id if entry else None},
        commit=False,
    )
    db.commit()
    return orders_service.get_order(db, actor, order.id)


def record_payment(db: Session, actor: User, ip: str | None, order_id: int, amount: int, note: str | None) -> dict:
    """ثبت دریافت وجهِ بعد از تحویل؛ بیش از مانده رد می‌شود."""
    order = orders_service.load_order(db, order_id, lock=True)
    if order.status != "delivered":
        raise AppError(409, "order_not_delivered", f"ثبت دریافت وجه فقط برای سفارش «{orders_service.STATUS_LABELS['delivered']}» ممکن است.")
    balance = order_money.delivered_amount(db, order_id) - order_money.received_amount(db, order_id)
    if amount > balance:
        raise AppError(422, "overpayment", f"مبلغ ({amount}) از مانده حساب این سفارش ({balance}) بیشتر است.")
    finance.assert_period_open(db, local_today())
    _receipt(db, actor, ip, order, amount, note)
    db.commit()
    return orders_service.get_order(db, actor, order.id)


def close(db: Session, actor: User, ip: str | None, order_id: int) -> dict:
    order = orders_service.load_order(db, order_id, lock=True)
    orders_service.require_transition(order, "closed")
    balance = order_money.delivered_amount(db, order_id) - order_money.received_amount(db, order_id)
    if balance > 0:
        raise AppError(409, "unpaid_balance", f"مانده حساب این سفارش {balance} ریال است؛ ابتدا دریافت وجه ثبت شود.")
    before = orders_service.order_snapshot(db, order)
    order.status = "closed"
    orders_service.finish_change(db, actor, ip, order, "order.close", before, {"balance": balance}, commit=False)
    db.commit()
    return orders_service.get_order(db, actor, order.id)
