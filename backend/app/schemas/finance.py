from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Amount = Annotated[int, Field(gt=0, le=10**13)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EntryCreate(_Strict):
    type: Literal["income", "expense", "receipt", "payment"]
    amount: Amount
    entry_date: date
    description: Description
    customer_id: int | None = None
    supplier_id: int | None = None
    order_id: int | None = None


class EntryUpdate(_Strict):
    """ویرایش پیش‌نویس؛ فقط فیلدهای ارسال‌شده تغییر می‌کنند (نوع سند ثابت است)."""

    amount: Amount | None = None
    entry_date: date | None = None
    description: Description | None = None
    customer_id: int | None = None
    supplier_id: int | None = None
    order_id: int | None = None


class VoidIn(_Strict):
    reason: Reason


class AmendIn(EntryUpdate):
    reason: Reason


class EntryOut(BaseModel):
    id: int
    type: str
    amount: int
    entry_date: date
    entry_date_jalali: str
    description: str | None
    status: str
    customer_id: int | None
    customer_name: str | None
    supplier_id: int | None
    supplier_name: str | None
    order_id: int | None
    approved_by: int | None
    approved_by_name: str | None
    reversal_of_id: int | None
    replaces_id: int | None
    is_effective: bool
    created_at: datetime
    # عملیات مجاز برای کاربر فعلی: edit | approve | void | amend
    actions: list[str]


class EntryPage(BaseModel):
    items: list[EntryOut]
    total: int
    limit: int
    offset: int


class AccountRow(BaseModel):
    party_id: int
    name: str
    is_active: bool
    debit: int
    credit: int
    balance: int  # بدهکار − بستانکار
    state: Literal["debtor", "creditor", "settled"]


class AccountPage(BaseModel):
    items: list[AccountRow]
    total: int
    limit: int
    offset: int


class StatementItem(BaseModel):
    id: int
    type: str
    amount: int
    signed_effect: int  # اثر بر مانده (بدهکار مثبت، بستانکار منفی؛ سند معکوس برعکس)
    entry_date: date
    entry_date_jalali: str
    description: str | None
    status: str
    order_id: int | None
    reversal_of_id: int | None
    running_balance: int


class StatementParty(BaseModel):
    id: int
    name: str
    kind: str


class Statement(BaseModel):
    party: StatementParty
    debit: int
    credit: int
    balance: int
    state: Literal["debtor", "creditor", "settled"]
    items: list[StatementItem]
    total: int
    limit: int
    offset: int
