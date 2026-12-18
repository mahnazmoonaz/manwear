from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, model_validator


class PartyAmount(BaseModel):
    party_id: int | None
    name: str
    amount: int


class FinanceSummary(BaseModel):
    sales: int
    expenses: int
    profit: int
    cash_in: int
    cash_out: int
    net_cash: int
    receivables: int
    payables: int
    draft_count: int
    draft_amount: int


class FinanceReport(BaseModel):
    date_from: date
    date_to: date
    as_of: date
    basis: str
    summary: FinanceSummary
    sales_by_customer: list[PartyAmount]
    expenses_by_supplier: list[PartyAmount]
    receivable_accounts: list[PartyAmount]
    payable_accounts: list[PartyAmount]


class PeriodCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: date
    end_date: date

    @model_validator(mode="after")
    def _range(self):
        if self.end_date < self.start_date:
            raise ValueError("تاریخ پایان نباید قبل از تاریخ شروع باشد.")
        return self


class PeriodOut(BaseModel):
    id: int
    start_date: date
    end_date: date
    start_jalali: str
    end_jalali: str
    status: str
    created_at: datetime
    # عملیات مجاز برای کاربر فعلی: close
    actions: list[str]


class Blocker(BaseModel):
    code: str
    message: str


class ClosePreview(BaseModel):
    period: PeriodOut
    summary: FinanceSummary
    effective_count: int
    draft_count: int
    draft_amount: int
    can_close: bool
    blockers: list[Blocker]
