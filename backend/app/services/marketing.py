"""بازاریابی پایه (بخش ۸.۳ spec): سرنخ، پیش‌فاکتور، تبدیل به سفارش، کمپین (فقط پیش‌نویس/تأیید) و تحلیل فروش.

ارسال پیام انبوه فقط وضعیت کمپین را «sent» ثبت می‌کند؛ کانال ارسالی پیاده نشده است.
"""
from datetime import date

from sqlalchemy import and_, func, literal_column, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import (
    Campaign, Customer, Lead, Order, OrderItem, Product, ProductMove, ProductVariant, Quote, QuoteItem, User,
)
from app.models.marketing import LEAD_STATUSES
from app.services import audit
from app.services import auth as auth_service
from app.services import orders as orders_service
from app.services import reporting
from app.services._crud import like_patterns

LEAD_LABELS = {"new": "جدید", "following": "در حال پیگیری", "quoted": "پیش‌فاکتور شده", "converted": "تبدیل‌شده", "lost": "از دست رفته"}
QUOTE_LABELS = {"draft": "پیش‌نویس", "sent": "ارسال‌شده", "accepted": "پذیرفته‌شده", "rejected": "ردشده", "converted": "تبدیل‌شده به سفارش"}
CAMPAIGN_LABELS = {"draft": "پیش‌نویس", "approved": "تأییدشده", "sent": "ارسال‌شده"}

# «converted» فقط از مسیر تبدیل پیش‌فاکتور به سفارش
LEAD_TRANSITIONS: dict[str, frozenset[str]] = {
    "new": frozenset({"following", "quoted", "lost"}),
    "following": frozenset({"quoted", "lost"}),
    "quoted": frozenset({"following", "lost"}),
    "converted": frozenset(),
    "lost": frozenset({"following"}),
}
QUOTE_TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"sent"}),
    "sent": frozenset({"accepted", "rejected"}),
    "accepted": frozenset({"converted"}),
    "rejected": frozenset(),
    "converted": frozenset(),
}
assert set(LEAD_TRANSITIONS) == set(LEAD_STATUSES)


def _page(items, total, limit, offset) -> dict:
    return {"items": items, "total": total, "limit": limit, "offset": offset}


# ====================== سرنخ ======================

def _lead(db: Session, lead_id: int, lock: bool = False) -> Lead:
    stmt = select(Lead).where(Lead.id == lead_id)
    if lock:
        stmt = stmt.with_for_update()
    lead = db.scalar(stmt)
    if lead is None:
        raise AppError(404, "lead_not_found", "سرنخ پیدا نشد.")
    return lead


def list_leads(db: Session, *, status: str | None, q: str | None, limit: int, offset: int) -> dict:
    conds = []
    if status:
        if status not in LEAD_STATUSES:
            raise AppError(422, "validation_error", "وضعیت واردشده معتبر نیست.")
        conds.append(Lead.status == status)
    if q and q.strip():
        from sqlalchemy import or_
        conds.append(or_(*[Lead.contact.ilike(p, escape="\\") for p in like_patterns(q)]))
    total = db.scalar(select(func.count()).select_from(Lead).where(*conds)) or 0
    rows = db.scalars(select(Lead).where(*conds).order_by(Lead.id.desc()).limit(limit).offset(offset)).all()
    return _page(list(rows), total, limit, offset)


def get_lead(db: Session, lead_id: int) -> Lead:
    return _lead(db, lead_id)


def create_lead(db: Session, actor: User, ip: str | None, data: dict) -> Lead:
    lead = Lead(contact=data["contact"], source=data.get("source"), status="new", created_by=actor.id)
    db.add(lead)
    db.flush()
    audit.record(db, user_id=actor.id, action="lead.create", entity="lead", entity_id=lead.id, before=None, after=audit.snapshot(lead), ip=ip)
    db.commit()
    return lead


def update_lead(db: Session, actor: User, ip: str | None, lead_id: int, changes: dict) -> Lead:
    lead = _lead(db, lead_id, lock=True)
    if changes.get("contact", "x") is None:
        raise AppError(422, "validation_error", "مقدار این فیلد نمی‌تواند خالی باشد.")
    before = audit.snapshot(lead)
    for key in ("contact", "source"):
        if key in changes:
            setattr(lead, key, changes[key])
    db.flush()
    after = audit.snapshot(lead)
    if before != after:
        audit.record(db, user_id=actor.id, action="lead.update", entity="lead", entity_id=lead.id, before=before, after=after, ip=ip)
        db.commit()
    return lead


def _lead_move(db: Session, actor: User, ip: str | None, lead: Lead, to: str, action: str, extra: dict | None = None) -> None:
    if to not in LEAD_TRANSITIONS[lead.status]:
        raise AppError(409, "invalid_transition", f"انتقال سرنخ از «{LEAD_LABELS[lead.status]}» به «{LEAD_LABELS[to]}» مجاز نیست.")
    before = audit.snapshot(lead)
    lead.status = to
    db.flush()
    audit.record(db, user_id=actor.id, action=action, entity="lead", entity_id=lead.id, before=before, after=audit.snapshot(lead) | (extra or {}), ip=ip)


def change_lead_status(db: Session, actor: User, ip: str | None, lead_id: int, to: str) -> Lead:
    lead = _lead(db, lead_id, lock=True)
    _lead_move(db, actor, ip, lead, to, "lead.status")
    db.commit()
    return lead


# ====================== پیش‌فاکتور ======================

def _quote(db: Session, quote_id: int, lock: bool = False) -> Quote:
    stmt = select(Quote).where(Quote.id == quote_id)
    if lock:
        stmt = stmt.with_for_update()
    quote = db.scalar(stmt)
    if quote is None:
        raise AppError(404, "quote_not_found", "پیش‌فاکتور پیدا نشد.")
    return quote


def _quote_items(db: Session, quote_id: int) -> list[QuoteItem]:
    return list(db.scalars(select(QuoteItem).where(QuoteItem.quote_id == quote_id).order_by(QuoteItem.id)))


def _quote_snapshot(db: Session, quote: Quote) -> dict:
    return audit.snapshot(quote) | {"items": [audit.snapshot(i) for i in _quote_items(db, quote.id)]}


def _party_name(db: Session, quote: Quote) -> str:
    if quote.customer_id:
        return db.get(Customer, quote.customer_id).name
    return db.get(Lead, quote.lead_id).contact


def quote_actions(db: Session, user: User, quote: Quote) -> list[str]:
    if not auth_service.has_permission(db, user, "quote:manage"):
        return []
    actions = {"draft": ["edit", "send"], "sent": ["accept", "reject"]}.get(quote.status, [])
    if quote.status == "accepted" and auth_service.has_permission(db, user, "order:create"):
        actions = ["convert"]
    return list(actions)


def _quote_row(db: Session, q: Quote) -> dict:
    return {
        "id": q.id, "lead_id": q.lead_id, "customer_id": q.customer_id, "party_name": _party_name(db, q),
        "total": q.total, "status": q.status, "created_at": q.created_at,
    }


def get_quote(db: Session, user: User, quote_id: int) -> dict:
    quote = _quote(db, quote_id)
    rows = db.execute(
        select(QuoteItem, ProductVariant, Product)
        .join(ProductVariant, ProductVariant.id == QuoteItem.variant_id)
        .join(Product, Product.id == ProductVariant.product_id)
        .where(QuoteItem.quote_id == quote.id)
        .order_by(QuoteItem.id)
    ).all()
    return _quote_row(db, quote) | {
        "items": [
            {
                "id": i.id, "variant_id": v.id, "product_name": p.name, "sku": v.sku, "size": v.size,
                "color": v.color, "qty": i.qty, "unit_price": i.unit_price, "line_total": i.qty * i.unit_price,
            }
            for i, v, p in rows
        ],
        "actions": quote_actions(db, user, quote),
    }


def list_quotes(db: Session, *, status: str | None, lead_id: int | None, customer_id: int | None, limit: int, offset: int) -> dict:
    conds = []
    if status:
        if status not in QUOTE_LABELS:
            raise AppError(422, "validation_error", "وضعیت واردشده معتبر نیست.")
        conds.append(Quote.status == status)
    if lead_id is not None:
        conds.append(Quote.lead_id == lead_id)
    if customer_id is not None:
        conds.append(Quote.customer_id == customer_id)
    total = db.scalar(select(func.count()).select_from(Quote).where(*conds)) or 0
    rows = db.scalars(select(Quote).where(*conds).order_by(Quote.id.desc()).limit(limit).offset(offset)).all()
    return _page([_quote_row(db, q) for q in rows], total, limit, offset)


def _check_quote_items(db: Session, items: list[dict]) -> None:
    orders_service._check_items(db, items)  # تکراری نبودن، وجود و فعال‌بودن نوع محصول


def _recalc(quote: Quote, items: list[QuoteItem]) -> None:
    quote.total = sum(i.qty * i.unit_price for i in items)


def create_quote(db: Session, actor: User, ip: str | None, data: dict) -> dict:
    lead_id, customer_id = data.get("lead_id"), data.get("customer_id")
    if lead_id is None and customer_id is None:
        raise AppError(422, "quote_party_required", "پیش‌فاکتور باید برای یک سرنخ یا یک مشتری باشد.")
    lead = _lead(db, lead_id, lock=True) if lead_id is not None else None
    if lead is not None and lead.status in ("converted", "lost"):
        raise AppError(422, "lead_closed", f"برای سرنخ «{LEAD_LABELS[lead.status]}» پیش‌فاکتور ثبت نمی‌شود.")
    if customer_id is not None:
        orders_service._check_customer(db, customer_id)
    _check_quote_items(db, data["items"])
    quote = Quote(lead_id=lead_id, customer_id=customer_id, status="draft", created_by=actor.id)
    db.add(quote)
    db.flush()
    items = [QuoteItem(quote_id=quote.id, created_by=actor.id, **i) for i in data["items"]]
    db.add_all(items)
    db.flush()
    _recalc(quote, items)
    db.flush()
    audit.record(db, user_id=actor.id, action="quote.create", entity="quote", entity_id=quote.id, before=None, after=_quote_snapshot(db, quote), ip=ip)
    if lead is not None and lead.status in ("new", "following"):
        _lead_move(db, actor, ip, lead, "quoted", "lead.status", {"reason": "quote_created", "quote_id": quote.id})
    db.commit()
    return get_quote(db, actor, quote.id)


def update_quote(db: Session, actor: User, ip: str | None, quote_id: int, changes: dict) -> dict:
    quote = _quote(db, quote_id, lock=True)
    if quote.status != "draft":
        raise AppError(409, "quote_not_editable", "فقط پیش‌فاکتور در وضعیت پیش‌نویس قابل ویرایش است.")
    _check_quote_items(db, changes["items"])
    before = _quote_snapshot(db, quote)
    for old in _quote_items(db, quote.id):
        db.delete(old)  # پیش‌فاکتور پیش‌نویس است و سند مالی/موجودی نیست؛ اقلام قبلی در before ممیزی می‌مانند
    db.flush()
    items = [QuoteItem(quote_id=quote.id, created_by=actor.id, **i) for i in changes["items"]]
    db.add_all(items)
    db.flush()
    _recalc(quote, items)
    db.flush()
    after = _quote_snapshot(db, quote)
    audit.record(db, user_id=actor.id, action="quote.update", entity="quote", entity_id=quote.id, before=before, after=after, ip=ip)
    db.commit()
    return get_quote(db, actor, quote.id)


def _quote_move(db: Session, actor: User, ip: str | None, quote: Quote, to: str, action: str, extra: dict | None = None) -> None:
    if to not in QUOTE_TRANSITIONS[quote.status]:
        raise AppError(409, "invalid_transition", f"انتقال پیش‌فاکتور از «{QUOTE_LABELS[quote.status]}» به «{QUOTE_LABELS[to]}» مجاز نیست.")
    before = _quote_snapshot(db, quote)
    quote.status = to
    db.flush()
    audit.record(db, user_id=actor.id, action=action, entity="quote", entity_id=quote.id, before=before, after=_quote_snapshot(db, quote) | (extra or {}), ip=ip)


def change_quote_status(db: Session, actor: User, ip: str | None, quote_id: int, to: str) -> dict:
    """ارسال به مشتری، پذیرش یا ردِ مشتری."""
    quote = _quote(db, quote_id, lock=True)
    _quote_move(db, actor, ip, quote, to, f"quote.{to}")
    db.commit()
    return get_quote(db, actor, quote.id)


def convert_quote(db: Session, actor: User, ip: str | None, quote_id: int, data: dict) -> dict:
    """تبدیل پیش‌فاکتورِ پذیرفته‌شده به سفارش پیش‌نویس، همه در یک تراکنش (بخش ۸.۳)."""
    if not auth_service.has_permission(db, actor, "order:create"):
        raise AppError(403, "forbidden", "شما اجازه انجام این کار را ندارید.")
    quote = _quote(db, quote_id, lock=True)
    if quote.status != "accepted":
        raise AppError(409, "quote_not_accepted", "فقط پیش‌فاکتوری که مشتری پذیرفته است به سفارش تبدیل می‌شود.")
    customer_id = quote.customer_id or data.get("customer_id")
    if customer_id is None:
        raise AppError(422, "customer_required", "برای تبدیل، مشتری را انتخاب کنید (این پیش‌فاکتور فقط سرنخ دارد).")
    if quote.customer_id and data.get("customer_id") not in (None, quote.customer_id):
        raise AppError(422, "customer_mismatch", "مشتری انتخاب‌شده با مشتری پیش‌فاکتور یکی نیست.")
    items = [{"variant_id": i.variant_id, "qty": i.qty, "unit_price": i.unit_price} for i in _quote_items(db, quote.id)]
    order = orders_service.create_order_record(db, actor, ip, {
        "customer_id": customer_id, "due_date": data["due_date"],
        "note": data.get("note") or f"از پیش‌فاکتور شماره {quote.id}", "items": items,
    })
    before = _quote_snapshot(db, quote)
    if quote.customer_id is None:
        quote.customer_id = customer_id
    quote.status = "converted"
    db.flush()
    audit.record(
        db, user_id=actor.id, action="quote.convert", entity="quote", entity_id=quote.id,
        before=before, after=_quote_snapshot(db, quote) | {"order_id": order.id}, ip=ip,
    )
    if quote.lead_id is not None:
        lead = _lead(db, quote.lead_id, lock=True)
        if lead.status != "converted":
            before_lead = audit.snapshot(lead)
            lead.status = "converted"
            db.flush()
            audit.record(db, user_id=actor.id, action="lead.status", entity="lead", entity_id=lead.id, before=before_lead,
                         after=audit.snapshot(lead) | {"reason": "quote_converted", "order_id": order.id}, ip=ip)
    db.commit()
    return {"quote": get_quote(db, actor, quote.id), "order_id": order.id}


# ====================== کمپین ======================

def _campaign(db: Session, campaign_id: int, lock: bool = False) -> Campaign:
    stmt = select(Campaign).where(Campaign.id == campaign_id)
    if lock:
        stmt = stmt.with_for_update()
    campaign = db.scalar(stmt)
    if campaign is None:
        raise AppError(404, "campaign_not_found", "کمپین پیدا نشد.")
    return campaign


def list_campaigns(db: Session, *, status: str | None, limit: int, offset: int) -> dict:
    conds = []
    if status:
        if status not in CAMPAIGN_LABELS:
            raise AppError(422, "validation_error", "وضعیت واردشده معتبر نیست.")
        conds.append(Campaign.status == status)
    total = db.scalar(select(func.count()).select_from(Campaign).where(*conds)) or 0
    rows = db.scalars(select(Campaign).where(*conds).order_by(Campaign.id.desc()).limit(limit).offset(offset)).all()
    return _page(list(rows), total, limit, offset)


def get_campaign(db: Session, campaign_id: int) -> Campaign:
    return _campaign(db, campaign_id)


def create_campaign(db: Session, actor: User, ip: str | None, data: dict) -> Campaign:
    campaign = Campaign(content=data["content"], status="draft", created_by=actor.id)
    db.add(campaign)
    db.flush()
    audit.record(db, user_id=actor.id, action="campaign.create", entity="campaign", entity_id=campaign.id, before=None, after=audit.snapshot(campaign), ip=ip)
    db.commit()
    return campaign


def update_campaign(db: Session, actor: User, ip: str | None, campaign_id: int, changes: dict) -> Campaign:
    campaign = _campaign(db, campaign_id, lock=True)
    if campaign.status != "draft":
        raise AppError(409, "campaign_not_editable", "فقط کمپین در وضعیت پیش‌نویس قابل ویرایش است.")
    before = audit.snapshot(campaign)
    campaign.content = changes["content"]
    db.flush()
    after = audit.snapshot(campaign)
    if before != after:
        audit.record(db, user_id=actor.id, action="campaign.update", entity="campaign", entity_id=campaign.id, before=before, after=after, ip=ip)
        db.commit()
    return campaign


def approve_campaign(db: Session, actor: User, ip: str | None, campaign_id: int) -> Campaign:
    campaign = _campaign(db, campaign_id, lock=True)
    if campaign.status != "draft":
        raise AppError(409, "invalid_transition", f"انتقال کمپین از «{CAMPAIGN_LABELS[campaign.status]}» به «{CAMPAIGN_LABELS['approved']}» مجاز نیست.")
    before = audit.snapshot(campaign)
    campaign.status = "approved"
    campaign.approved_by = actor.id
    db.flush()
    audit.record(db, user_id=actor.id, action="campaign.approve", entity="campaign", entity_id=campaign.id, before=before, after=audit.snapshot(campaign), ip=ip)
    db.commit()
    return campaign


def send_campaign(db: Session, actor: User, ip: str | None, campaign_id: int) -> Campaign:
    """فقط ثبت وضعیت «ارسال‌شده»؛ پیامی به‌صورت واقعی ارسال نمی‌شود."""
    campaign = _campaign(db, campaign_id, lock=True)
    if campaign.status != "approved":
        raise AppError(409, "campaign_not_approved", "فقط کمپین تأییدشده قابل ارسال است.")
    before = audit.snapshot(campaign)
    campaign.status = "sent"
    db.flush()
    audit.record(db, user_id=actor.id, action="campaign.send", entity="campaign", entity_id=campaign.id, before=before, after=audit.snapshot(campaign), ip=ip)
    db.commit()
    return campaign


# ====================== تحلیل فروش ======================

def sales_analysis(db: Session, date_from: date, date_to: date) -> dict:
    """پرفروش‌ترین محصول و مشتری تکراری بر پایهٔ سفارش‌های تحویل‌شده در بازه (همان مبنای گزارش فروش) + قیف سرنخ."""
    start, end = reporting._range(date_from, date_to)
    sales = reporting.sales_report(db, date_from, date_to)
    top_products = [{"product_name": p["product_name"], "qty": p["qty"], "amount": p["amount"]} for p in sales["by_product"][:10]]

    rows = db.execute(
        select(Order.id, Customer.id, Customer.name, ProductMove.qty, OrderItem.unit_price)
        .join(Customer, Customer.id == Order.customer_id)
        .join(ProductMove, and_(ProductMove.ref_type == "order", ProductMove.ref_id == Order.id, ProductMove.type == "delivery"))
        .join(OrderItem, and_(OrderItem.order_id == Order.id, OrderItem.variant_id == ProductMove.variant_id))
        .where(Order.delivered_at >= start, Order.delivered_at < end)
    ).all()
    customers: dict[int, dict] = {}
    for order_id, cid, name, qty, price in rows:
        c = customers.setdefault(cid, {"customer_id": cid, "customer_name": name, "orders": set(), "amount": 0})
        c["orders"].add(order_id)
        c["amount"] += -int(qty) * price
    repeat = [
        {"customer_id": c["customer_id"], "customer_name": c["customer_name"], "orders_count": len(c["orders"]), "amount": c["amount"]}
        for c in customers.values() if len(c["orders"]) >= 2
    ]
    repeat.sort(key=lambda c: (-c["orders_count"], -c["amount"], c["customer_id"]))

    lead_conds = (Lead.created_at >= start, Lead.created_at < end)
    by_status = dict(db.execute(select(Lead.status, func.count()).where(*lead_conds).group_by(Lead.status)).all())
    source_key = func.coalesce(Lead.source, literal_column("'نامشخص'"))
    by_source = db.execute(select(source_key, func.count()).where(*lead_conds).group_by(source_key)).all()
    total = sum(by_status.values())
    return {
        "date_from": date_from, "date_to": date_to, "top_products": top_products, "repeat_customers": repeat,
        "leads_total": total,
        "leads_by_status": [{"key": s, "count": by_status.get(s, 0)} for s in LEAD_STATUSES],
        "leads_by_source": sorted(({"key": k, "count": n} for k, n in by_source), key=lambda r: (-r["count"], r["key"])),
        "lead_conversion_rate": round(by_status.get("converted", 0) / total, 4) if total else None,
    }
