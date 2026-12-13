from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.catalog import Num

Rate = Annotated[int, Field(ge=0, le=10**12)]
Percent = Annotated[Decimal, Field(ge=0, le=500, max_digits=6, decimal_places=2)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LaborRateIn(_Strict):
    step_code: str = Field(min_length=1, max_length=30)
    amount: Rate  # ریال به‌ازای هر قطعهٔ پردازش‌شده در آن مرحله


class OverheadIn(_Strict):
    percent: Percent
    base: Literal["labor", "materials"]  # درصد از دستمزد یا از مواد


class ParamsIn(_Strict):
    """فقط موارد ارسال‌شده به‌روز می‌شوند؛ چیزی حذف نمی‌شود (برای غیرفعال‌کردن سربار درصد را صفر کنید)."""

    labor_rates: list[LaborRateIn] = Field(default_factory=list, max_length=20)
    overhead: OverheadIn | None = None

    @model_validator(mode="after")
    def _something(self):
        if not self.labor_rates and self.overhead is None:
            raise ValueError("حداقل یک نرخ دستمزد یا سربار را ارسال کنید.")
        return self


class LaborRateOut(BaseModel):
    step_code: str
    step_name: str
    amount: int | None


class OverheadOut(BaseModel):
    percent: Num
    base: Literal["labor", "materials"]


class ParamsOut(BaseModel):
    labor_rates: list[LaborRateOut]
    overhead: OverheadOut | None


class MaterialLine(BaseModel):
    material_id: int
    name: str
    unit: str
    qty: float
    avg_cost: int | None
    amount: int


class LaborLine(BaseModel):
    step_code: str
    name: str
    rate: int | None
    qty: int
    amount: int


class OverheadLine(BaseModel):
    percent: float | None
    base: str | None
    amount: int


class Warning(BaseModel):
    code: str
    message: str


class CostReport(BaseModel):
    order_id: int
    frozen: bool
    frozen_at: datetime | None
    provisional: bool
    materials: list[MaterialLine]
    labor: list[LaborLine]
    overhead: OverheadLine
    materials_cost: int
    labor_cost: int
    overhead_cost: int
    total_cost: int
    qty: int
    unit_cost: int | None
    warnings: list[Warning]


class CostRow(BaseModel):
    order_id: int
    customer_name: str
    delivered_at: datetime | None
    delivered_qty: int
    materials_cost: int
    labor_cost: int
    overhead_cost: int
    total_cost: int
    unit_cost: int | None
    has_warnings: bool


class CostPage(BaseModel):
    items: list[CostRow]
    total: int
    limit: int
    offset: int
