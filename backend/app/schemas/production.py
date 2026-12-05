from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Count = Annotated[int, Field(ge=0, le=1_000_000)]
StepCode = Literal["cutting", "sewing", "ironing", "packaging"]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunCreate(_Strict):
    order_id: int


class LogIn(_Strict):
    step_code: StepCode
    good: Count = 0
    defective: Count = 0
    scrap: Count = 0


class QcIn(_Strict):
    result: Literal["pass", "fail"]
    reason: Reason | None = None
    # فقط برای «رد»: تعداد قطعات معیوبی که در همین بازرسی دیده شده (صفر یعنی فقط قطعات معیوب مراحل قبل)
    defective_qty: Count = 0

    @model_validator(mode="after")
    def _fail_needs_reason(self):
        if self.result == "fail" and not self.reason:
            raise ValueError("برای رد کنترل کیفیت علت را بنویسید.")
        if self.result == "pass" and self.defective_qty:
            raise ValueError("برای قبول، تعداد معیوب نباید ثبت شود.")
        return self


class DecisionIn(_Strict):
    decision: Literal["rework", "accept", "reject"]
    step_code: StepCode | None = None  # فقط برای دوباره‌کاری: مرحله‌ای که قطعات به آن برمی‌گردند


class RunRef(BaseModel):
    id: int


class StageOut(BaseModel):
    code: str
    name: str
    input: int
    good: int
    defective: int
    scrap: int
    wip: int
    waste_rate: float | None


class CheckOut(BaseModel):
    id: int
    result: str
    reason: str | None
    decision: str | None
    decided_by_name: str | None
    created_at: datetime


class LogOut(BaseModel):
    id: int
    step_code: str
    step_name: str
    good: int
    defective: int
    scrap: int
    operator_name: str | None
    at: datetime


class RunDetail(BaseModel):
    id: int
    order_id: int
    customer_name: str
    order_status: str
    status: str
    created_at: datetime
    ordered_qty: int
    stages: list[StageOut]
    outstanding_defects: int
    accepted_qty: int
    rejected_qty: int
    final_good: int
    waste_rate: float | None
    pending_decision: bool
    checks: list[CheckOut]
    logs: list[LogOut]
    # عملیات مجاز برای کاربر فعلی: log | qc | decide
    actions: list[str]


class RunRow(BaseModel):
    id: int
    order_id: int
    customer_name: str
    status: str
    ordered_qty: int
    final_good: int
    waste_rate: float | None
    created_at: datetime


class RunPage(BaseModel):
    items: list[RunRow]
    total: int
    limit: int
    offset: int
