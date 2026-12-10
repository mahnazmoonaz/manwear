"""اسناد مالی (بخش ۸.۲ spec): ثبت، تأیید، ابطال با سند معکوس، اصلاح و مانده حساب‌ها.

وضعیت سند: draft → approved → void. هیچ سندی حذف نمی‌شود.
  - ابطال سند تأییدشده: یک «سند معکوس» (reversal_of_id) با همان نوع/مبلغ/طرف‌حساب و همان تاریخ ساخته می‌شود؛
    اثر سند معکوس در مانده‌ها منفی است، پس اثر سند اصلی صفر می‌شود و سند اصلی «void» می‌ماند.
  - ابطال پیش‌نویس: هیچ اثری ندارد؛ بدون سند معکوس به void می‌رود.
  - اصلاح سند تأییدشده (finance.amend): ابطال سند قبلی + ثبت سند جدیدِ تأییدشده (replaces_id)، همه در یک تراکنش.

اثر در مانده: «مؤثر» = سندهای approved و سندهای void که قبلاً تأیید شده‌اند (هر دو همراه سند معکوسشان) ؛ پیش‌نویس و
پیش‌نویسِ لغوشده اثری ندارند.
  مانده مشتری  = Σ بدهکار − Σ بستانکار = Σ فروش(income) − Σ دریافت(receipt)  (مثبت: مشتری بدهکار است)
  مانده تأمین‌کننده = Σ پرداخت(payment) − Σ هزینه/خرید(expense)             (منفی: ما به تأمین‌کننده بدهکاریم)

دورهٔ حسابداریِ بسته: ثبت یا تغییر سندی که تاریخش در آن دوره است ممنوع است (assert_period_open).
"""
from datetime import date

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.core import jalali
from app.core.errors import AppError
from app.core.timeutil import local_today
from app.models import AccountingPeriod, Customer, FinancialEntry, Order, Supplier, User
from app.services import audit
from app.services import auth as auth_service

TYPE_LABELS = {"income": "فروش", "expense": "هزینه", "receipt": "دریافت", "payment": "پرداخت"}
STATUS_LABELS = {"draft": "پیش‌نویس", "approved": "تأییدشده", "void": "باطل"}
# طرف حساب و سمتِ حساب هر نوع سند
CUSTOMER_SIDE = {"income": "debit", "receipt": "credit"}
SUPPLIER_SIDE = {"payment": "debit", "expense": "credit"}
EDITABLE_FIELDS = ("amount", "entry_date", "description", "customer_id", "supplier_id", "order_id")


# ---------- دورهٔ بسته ----------

def assert_period_open(db: Session, when: date) -> None:
    closed = db.scalar(
        select(AccountingPeriod.id).where(
            AccountingPeriod.status == "closed", AccountingPeriod.start_date <= when, AccountingPeriod.end_date >= when
        )
    )
    if closed is not None:
        raise AppError(409, "period_closed", "این تاریخ در دورهٔ حسابداریِ بسته‌شده است؛ ثبت یا تغییر سند مجاز نیست.")


def _closed_ranges(db: Session) -> list[tuple[date, date]]:
    return [(p.start_date, p.end_date) for p in db.scalars(select(AccountingPeriod).where(AccountingPeriod.status == "closed"))]


# ---------- مجوزها ----------

def _perms(db: Session, user: User) -> dict[str, bool]:
    can = lambda code: auth_service.has_permission(db, user, code)  # noqa: E731
    return {"entry": can("finance:entry"), "pay": can("finance.pay"), "void": can("sensitive.void"), "amend": can("finance.amend")}


def _require(db: Session, user: User, code: str, message: str) -> None:
    if not auth_service.has_permission(db, user, code):
        raise AppError(403, "forbidden", message)


# ---------- اعتبارسنجی ----------

def _check_date(db: Session, when: date) -> None:
    if when > local_today():
        raise AppError(422, "date_in_future", "تاریخ سند نمی‌تواند در آینده باشد.")
    assert_period_open(db, when)


def _resolve_links(db: Session, type_: str, customer_id: int | None, supplier_id: int | None, order_id: int | None):
    """قواعد طرف‌حساب هر نوع سند؛ مشتریِ سندِ مرتبط با سفارش از خود سفارش گرفته می‌شود."""
    customer_side = type_ in CUSTOMER_SIDE
    if customer_side and supplier_id is not None:
        raise AppError(422, "party_mismatch", "برای سند فروش/دریافت، تأمین‌کننده مجاز نیست.")
    if not customer_side and customer_id is not None:
        raise AppError(422, "party_mismatch", "برای سند هزینه/پرداخت، مشتری مجاز نیست.")
    if order_id is not None:
        order = db.get(Order, order_id)
        if order is None:
            raise AppError(422, "order_not_found", "سفارش انتخاب‌شده وجود ندارد.")
        if customer_side:
            if customer_id is not None and customer_id != order.customer_id:
                raise AppError(422, "order_customer_mismatch", "مشتری سند با مشتری سفارش یکی نیست.")
            customer_id = order.customer_id
    if customer_id is not None and db.get(Customer, customer_id) is None:
        raise AppError(422, "customer_not_found", "مشتری انتخاب‌شده وجود ندارد.")
    if supplier_id is not None and db.get(Supplier, supplier_id) is None:
        raise AppError(422, "supplier_not_found", "تأمین‌کنندهٔ انتخاب‌شده وجود ندارد.")
    if type_ == "receipt" and customer_id is None:
        raise AppError(422, "party_required", "برای سند دریافت، مشتری الزامی است.")
    if type_ == "payment" and supplier_id is None:
        raise AppError(422, "party_required", "برای سند پرداخت، تأمین‌کننده الزامی است.")
    return customer_id, supplier_id, order_id


def _load(db: Session, entry_id: int, lock: bool = False) -> FinancialEntry:
    stmt = select(FinancialEntry).where(FinancialEntry.id == entry_id)
    if lock:
        stmt = stmt.with_for_update()
    entry = db.scalar(stmt)
    if entry is None:
        raise AppError(404, "entry_not_found", "سند مالی پیدا نشد.")
    return entry


# ---------- نمای خروجی ----------

def _is_effective(e: FinancialEntry) -> bool:
    return e.status == "approved" or (e.status == "void" and e.approved_by is not None)


def _actions(e: FinancialEntry, perms: dict[str, bool], closed: list[tuple[date, date]]) -> list[str]:
    if e.reversal_of_id is not None or any(a <= e.entry_date <= b for a, b in closed):
        return []
    acts: list[str] = []
    if e.status == "draft":
        if perms["entry"]:
            acts.append("edit")
        if (e.type != "payment" and perms["entry"]) or (e.type == "payment" and perms["pay"]):
            acts.append("approve")
        if perms["entry"]:
            acts.append("void")
    elif e.status == "approved":
        if perms["void"]:
            acts.append("void")
        if perms["amend"]:
            acts.append("amend")
    return acts


def _views(db: Session, entries: list[FinancialEntry], user: User) -> list[dict]:
    perms, closed = _perms(db, user), _closed_ranges(db)
    customers = {c.id: c.name for c in db.scalars(select(Customer).where(Customer.id.in_({e.customer_id for e in entries if e.customer_id})))}
    suppliers = {s.id: s.name for s in db.scalars(select(Supplier).where(Supplier.id.in_({e.supplier_id for e in entries if e.supplier_id})))}
    users = {u.id: (u.full_name or u.username) for u in db.scalars(select(User).where(User.id.in_({e.approved_by for e in entries if e.approved_by})))}
    return [
        {
            "id": e.id, "type": e.type, "amount": e.amount, "entry_date": e.entry_date,
            "entry_date_jalali": jalali.format_jalali(e.entry_date), "description": e.description, "status": e.status,
            "customer_id": e.customer_id, "customer_name": customers.get(e.customer_id),
            "supplier_id": e.supplier_id, "supplier_name": suppliers.get(e.supplier_id), "order_id": e.order_id,
            "approved_by": e.approved_by, "approved_by_name": users.get(e.approved_by),
            "reversal_of_id": e.reversal_of_id, "replaces_id": e.replaces_id, "is_effective": _is_effective(e),
            "created_at": e.created_at, "actions": _actions(e, perms, closed),
        }
        for e in entries
    ]


def get_entry(db: Session, user: User, entry_id: int) -> dict:
    return _views(db, [_load(db, entry_id)], user)[0]


def list_entries(
    db: Session, user: User, *, type_: str | None, status: str | None, customer_id: int | None, supplier_id: int | None,
    order_id: int | None, date_from: date | None, date_to: date | None, limit: int, offset: int,
) -> tuple[list[dict], int]:
    conditions = []
    for column, value in ((FinancialEntry.type, type_), (FinancialEntry.status, status), (FinancialEntry.customer_id, customer_id),
                          (FinancialEntry.supplier_id, supplier_id), (FinancialEntry.order_id, order_id)):
        if value is not None:
            conditions.append(column == value)
    if date_from:
        conditions.append(FinancialEntry.entry_date >= date_from)
    if date_to:
        conditions.append(FinancialEntry.entry_date <= date_to)
    total = db.scalar(select(func.count()).select_from(FinancialEntry).where(*conditions)) or 0
    rows = list(db.scalars(
        select(FinancialEntry).where(*conditions).order_by(FinancialEntry.entry_date.desc(), FinancialEntry.id.desc()).limit(limit).offset(offset)
    ))
    return _views(db, rows, user), total


# ---------- عملیات ----------

def _record(db: Session, actor: User, ip: str | None, action: str, entry: FinancialEntry, before: dict | None, extra: dict | None = None) -> None:
    audit.record(
        db, user_id=actor.id, action=action, entity="financial_entry", entity_id=entry.id,
        before=before, after=audit.snapshot(entry) | (extra or {}), ip=ip,
    )


def create_entry(db: Session, actor: User, ip: str | None, data: dict) -> dict:
    _check_date(db, data["entry_date"])
    customer_id, supplier_id, order_id = _resolve_links(db, data["type"], data.get("customer_id"), data.get("supplier_id"), data.get("order_id"))
    entry = FinancialEntry(
        type=data["type"], amount=data["amount"], entry_date=data["entry_date"], description=data["description"],
        customer_id=customer_id, supplier_id=supplier_id, order_id=order_id, status="draft", created_by=actor.id,
    )
    db.add(entry)
    db.flush()
    _record(db, actor, ip, "finance.entry.create", entry, None)
    db.commit()
    return get_entry(db, actor, entry.id)


def update_draft(db: Session, actor: User, ip: str | None, entry_id: int, changes: dict) -> dict:
    entry = _load(db, entry_id, lock=True)
    if entry.status != "draft" or entry.reversal_of_id is not None:
        raise AppError(409, "entry_not_draft", "فقط سند پیش‌نویس قابل ویرایش است؛ برای سند تأییدشده از «اصلاح» استفاده کنید.")
    for key in ("amount", "entry_date", "description"):
        if key in changes and changes[key] is None:
            raise AppError(422, "validation_error", "مقدار این فیلد نمی‌تواند خالی باشد.")
    merged = {k: changes.get(k, getattr(entry, k)) for k in EDITABLE_FIELDS}
    assert_period_open(db, entry.entry_date)          # سندی که در دورهٔ بسته است تغییر نمی‌کند
    _check_date(db, merged["entry_date"])             # و به دورهٔ بسته هم منتقل نمی‌شود
    customer_id, supplier_id, order_id = _resolve_links(db, entry.type, merged["customer_id"], merged["supplier_id"], merged["order_id"])
    before = audit.snapshot(entry)
    entry.amount, entry.entry_date, entry.description = merged["amount"], merged["entry_date"], merged["description"]
    entry.customer_id, entry.supplier_id, entry.order_id = customer_id, supplier_id, order_id
    db.flush()
    db.refresh(entry)
    if {k: v for k, v in audit.snapshot(entry).items() if k != "updated_at"} != {k: v for k, v in before.items() if k != "updated_at"}:
        _record(db, actor, ip, "finance.entry.update", entry, before)
    db.commit()
    return get_entry(db, actor, entry.id)


def approve(db: Session, actor: User, ip: str | None, entry_id: int) -> dict:
    entry = _load(db, entry_id, lock=True)
    if entry.status != "draft" or entry.reversal_of_id is not None:
        raise AppError(409, "invalid_transition", f"سند در وضعیت «{STATUS_LABELS[entry.status]}» قابل تأیید نیست.")
    if entry.type == "payment":
        _require(db, actor, "finance.pay", "تأیید سند پرداخت فقط با مجوز مدیر (finance.pay) ممکن است.")
    assert_period_open(db, entry.entry_date)
    before = audit.snapshot(entry)
    entry.status = "approved"
    entry.approved_by = actor.id
    db.flush()
    db.refresh(entry)
    _record(db, actor, ip, "finance.entry.approve", entry, before)
    db.commit()
    return get_entry(db, actor, entry.id)


def _reversal(db: Session, actor: User, ip: str | None, entry: FinancialEntry, reason: str) -> FinancialEntry:
    """سند معکوس: همان نوع/مبلغ/طرف‌حساب/تاریخِ سند اصلی؛ اثرش در مانده‌ها منفی است."""
    rev = FinancialEntry(
        type=entry.type, amount=entry.amount, entry_date=entry.entry_date, status="approved", approved_by=actor.id,
        description=f"ابطال سند شمارهٔ {entry.id}: {reason}", customer_id=entry.customer_id, supplier_id=entry.supplier_id,
        order_id=entry.order_id, reversal_of_id=entry.id, created_by=actor.id,
    )
    db.add(rev)
    db.flush()
    _record(db, actor, ip, "finance.entry.reversal", rev, None, {"reason": reason})
    return rev


def void(db: Session, actor: User, ip: str | None, entry_id: int, reason: str) -> dict:
    entry = _load(db, entry_id, lock=True)
    if entry.reversal_of_id is not None:
        raise AppError(409, "cannot_void_reversal", "سند معکوس قابل ابطال نیست.")
    if entry.status == "void":
        raise AppError(409, "already_void", "این سند قبلاً باطل شده است.")
    before = audit.snapshot(entry)
    if entry.status == "draft":
        assert_period_open(db, entry.entry_date)
        entry.status = "void"      # approved_by خالی می‌ماند: هرگز اثر مالی نداشته
        db.flush()
        db.refresh(entry)
        _record(db, actor, ip, "finance.entry.cancel_draft", entry, before, {"reason": reason})
    else:
        _require(db, actor, "sensitive.void", "ابطال سند تأییدشده فقط با مجوز مدیر ممکن است.")
        assert_period_open(db, entry.entry_date)
        rev = _reversal(db, actor, ip, entry, reason)
        entry.status = "void"
        db.flush()
        db.refresh(entry)
        _record(db, actor, ip, "finance.entry.void", entry, before, {"reason": reason, "reversal_id": rev.id})
    db.commit()
    return get_entry(db, actor, entry.id)


def amend(db: Session, actor: User, ip: str | None, entry_id: int, changes: dict, reason: str) -> dict:
    """اصلاح سند تأییدشده: ابطال با سند معکوس + سند جدیدِ تأییدشده، یک‌جا (finance.amend)."""
    _require(db, actor, "finance.amend", "اصلاح سند فقط با مجوز مدیر ممکن است.")
    entry = _load(db, entry_id, lock=True)
    if entry.status != "approved" or entry.reversal_of_id is not None:
        raise AppError(409, "entry_not_approved", "فقط سند تأییدشده قابل اصلاح است (پیش‌نویس را ویرایش کنید).")
    for key in ("amount", "entry_date", "description"):
        if key in changes and changes[key] is None:
            raise AppError(422, "validation_error", "مقدار این فیلد نمی‌تواند خالی باشد.")
    merged = {k: changes.get(k, getattr(entry, k)) for k in EDITABLE_FIELDS}
    if all(merged[k] == getattr(entry, k) for k in EDITABLE_FIELDS):
        raise AppError(422, "no_changes", "هیچ تغییری برای اصلاح ارسال نشده است.")
    assert_period_open(db, entry.entry_date)
    _check_date(db, merged["entry_date"])
    customer_id, supplier_id, order_id = _resolve_links(db, entry.type, merged["customer_id"], merged["supplier_id"], merged["order_id"])

    before = audit.snapshot(entry)
    rev = _reversal(db, actor, ip, entry, f"اصلاح — {reason}")
    entry.status = "void"
    new = FinancialEntry(
        type=entry.type, amount=merged["amount"], entry_date=merged["entry_date"], description=merged["description"],
        customer_id=customer_id, supplier_id=supplier_id, order_id=order_id, status="approved", approved_by=actor.id,
        replaces_id=entry.id, created_by=actor.id,
    )
    db.add(new)
    db.flush()
    db.refresh(entry)
    _record(db, actor, ip, "finance.entry.amend", entry, before, {"reason": reason, "reversal_id": rev.id, "replacement_id": new.id})
    _record(db, actor, ip, "finance.entry.create", new, None, {"replaces": entry.id})
    db.commit()
    return get_entry(db, actor, new.id)


# ---------- مانده حساب ----------

PARTIES = {
    "customer": (FinancialEntry.customer_id, Customer, CUSTOMER_SIDE),
    "supplier": (FinancialEntry.supplier_id, Supplier, SUPPLIER_SIDE),
}


def _signed():
    return FinancialEntry.amount * case((FinancialEntry.reversal_of_id.is_not(None), -1), else_=1)


def _effective_clause():
    return or_(FinancialEntry.status == "approved", and_(FinancialEntry.status == "void", FinancialEntry.approved_by.is_not(None)))


def _side_sum(side_map: dict[str, str], side: str):
    types = [t for t, s in side_map.items() if s == side]
    return func.coalesce(func.sum(case((FinancialEntry.type.in_(types), _signed()), else_=0)), 0)


def _state(balance: int) -> str:
    return "debtor" if balance > 0 else "creditor" if balance < 0 else "settled"


def accounts(db: Session, party: str, *, q: str | None, limit: int, offset: int) -> tuple[list[dict], int]:
    column, model, side_map = PARTIES[party]
    debit, credit = _side_sum(side_map, "debit"), _side_sum(side_map, "credit")
    base = (
        select(model.id, model.name, model.is_active, debit.label("debit"), credit.label("credit"))
        .join(FinancialEntry, column == model.id)
        .where(_effective_clause(), FinancialEntry.type.in_(list(side_map)))
        .group_by(model.id, model.name, model.is_active)
    )
    if q and q.strip():
        from app.services._crud import like_patterns

        base = base.where(or_(*[model.name.ilike(p, escape="\\") for p in like_patterns(q)]))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.execute(base.order_by(model.name, model.id).limit(limit).offset(offset)).all()
    return [
        {"party_id": r.id, "name": r.name, "is_active": r.is_active, "debit": int(r.debit), "credit": int(r.credit),
         "balance": int(r.debit) - int(r.credit), "state": _state(int(r.debit) - int(r.credit))}
        for r in rows
    ], total


def statement(db: Session, party: str, party_id: int, *, limit: int, offset: int) -> dict:
    column, model, side_map = PARTIES[party]
    owner = db.get(model, party_id)
    if owner is None:
        raise AppError(404, "party_not_found", "طرف حساب پیدا نشد.")
    base_where = [column == party_id, _effective_clause(), FinancialEntry.type.in_(list(side_map))]
    debit, credit = (int(db.scalar(select(_side_sum(side_map, s)).where(*base_where))) for s in ("debit", "credit"))
    effect = case(
        (FinancialEntry.type.in_([t for t, s in side_map.items() if s == "debit"]), _signed()), else_=-_signed()
    )
    running = func.sum(effect).over(order_by=(FinancialEntry.entry_date, FinancialEntry.id)).label("running")
    sub = select(FinancialEntry, effect.label("effect"), running).where(*base_where).subquery()
    total = db.scalar(select(func.count()).select_from(FinancialEntry).where(*base_where)) or 0
    rows = db.execute(select(sub).order_by(sub.c.entry_date.desc(), sub.c.id.desc()).limit(limit).offset(offset)).mappings().all()
    return {
        "party": {"id": owner.id, "name": owner.name, "kind": party}, "debit": debit, "credit": credit,
        "balance": debit - credit, "state": _state(debit - credit),
        "items": [
            {"id": r["id"], "type": r["type"], "amount": r["amount"], "signed_effect": int(r["effect"]), "entry_date": r["entry_date"],
             "entry_date_jalali": jalali.format_jalali(r["entry_date"]), "description": r["description"], "status": r["status"],
             "order_id": r["order_id"], "reversal_of_id": r["reversal_of_id"], "running_balance": int(r["running"])}
            for r in rows
        ],
        "total": total, "limit": limit, "offset": offset,
    }
