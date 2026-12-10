from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db
from app.core.errors import AppError
from app.core.permissions import require_permission
from app.models import User
from app.models.finance import ENTRY_STATUSES, ENTRY_TYPES
from app.schemas.finance import AccountPage, AmendIn, EntryCreate, EntryOut, EntryPage, EntryUpdate, Statement, VoidIn
from app.services import finance as finance_service

router = APIRouter(prefix="/finance", tags=["finance"])
can_read = require_permission("finance:read")
can_enter = require_permission("finance:entry")


@router.get("/entries", response_model=EntryPage)
def list_entries(
    type: str | None = None,
    status: str | None = None,
    customer_id: int | None = None,
    supplier_id: int | None = None,
    order_id: int | None = None,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(can_read),
    db: Session = Depends(get_db),
):
    if (type is not None and type not in ENTRY_TYPES) or (status is not None and status not in ENTRY_STATUSES):
        raise AppError(422, "validation_error", "نوع یا وضعیت واردشده معتبر نیست.")
    items, total = finance_service.list_entries(
        db, user, type_=type, status=status, customer_id=customer_id, supplier_id=supplier_id, order_id=order_id,
        date_from=date_from, date_to=date_to, limit=limit, offset=offset,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post("/entries", response_model=EntryOut, status_code=201)
def create_entry(body: EntryCreate, actor: User = Depends(can_enter), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    """ثبت سند مالی (پیش‌نویس)؛ تاریخ در دورهٔ بسته‌شده مجاز نیست."""
    return finance_service.create_entry(db, actor, ip, body.model_dump())


@router.get("/entries/{entry_id}", response_model=EntryOut)
def get_entry(entry_id: int, user: User = Depends(can_read), db: Session = Depends(get_db)):
    return finance_service.get_entry(db, user, entry_id)


@router.patch("/entries/{entry_id}", response_model=EntryOut)
def update_entry(
    entry_id: int, body: EntryUpdate, actor: User = Depends(can_enter), db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    """ویرایش سند پیش‌نویس."""
    return finance_service.update_draft(db, actor, ip, entry_id, body.model_dump(exclude_unset=True))


@router.post("/entries/{entry_id}/approve", response_model=EntryOut)
def approve_entry(entry_id: int, actor: User = Depends(can_enter), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    """تأیید سند؛ تأیید سند پرداخت فقط با مجوز مدیر (finance.pay)."""
    return finance_service.approve(db, actor, ip, entry_id)


@router.post("/entries/{entry_id}/void", response_model=EntryOut)
def void_entry(entry_id: int, body: VoidIn, actor: User = Depends(can_enter), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    """ابطال: پیش‌نویس لغو می‌شود؛ سند تأییدشده با سند معکوس باطل می‌شود (فقط مجوز sensitive.void)."""
    return finance_service.void(db, actor, ip, entry_id, body.reason)


@router.post("/entries/{entry_id}/amend", response_model=EntryOut)
def amend_entry(
    entry_id: int, body: AmendIn, actor: User = Depends(require_permission("finance.amend")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    """اصلاح سند تأییدشده (ابطال با سند معکوس + سند جدید)؛ خروجی سند جدید است."""
    changes = body.model_dump(exclude_unset=True)
    reason = changes.pop("reason")
    return finance_service.amend(db, actor, ip, entry_id, changes, reason)


@router.get("/accounts/{party}", response_model=AccountPage)
def accounts(
    party: Literal["customer", "supplier"],
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(can_read),
    db: Session = Depends(get_db),
):
    """مانده حساب مشتریان یا تأمین‌کنندگان (بدهکار − بستانکار) فقط از سندهای مؤثر."""
    items, total = finance_service.accounts(db, party, q=q, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/accounts/{party}/{party_id}", response_model=Statement)
def statement(
    party: Literal["customer", "supplier"], party_id: int,
    limit: int = Query(default=20, ge=1, le=200), offset: int = Query(default=0, ge=0),
    _: User = Depends(can_read), db: Session = Depends(get_db),
):
    """صورت‌حساب یک مشتری/تأمین‌کننده با مانده پس از هر سند."""
    return finance_service.statement(db, party, party_id, limit=limit, offset=offset)
