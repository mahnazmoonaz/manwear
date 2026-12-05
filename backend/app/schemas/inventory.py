from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.catalog import Num
from app.schemas.orders import Reason

PosQty = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]
SignedQty = Annotated[Decimal, Field(max_digits=14, decimal_places=3)]
UnitCost = Annotated[int, Field(gt=0, le=10**13)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReceiptIn(_Strict):
    material_id: int
    qty: PosQty
    unit_cost: UnitCost  # ریال به‌ازای هر واحد؛ مبنای میانگین موزون بهای ماده


class IssueLineIn(_Strict):
    material_id: int
    qty: PosQty


class IssueIn(_Strict):
    order_id: int
    items: list[IssueLineIn] = Field(min_length=1, max_length=50)


class AdjustIn(_Strict):
    """مقدار مثبت = افزایش موجودی، منفی = کاهش. علت الزامی است."""

    material_id: int
    qty: SignedQty
    reason: Reason

    @field_validator("qty")
    @classmethod
    def _not_zero(cls, v: Decimal) -> Decimal:
        if v == 0:
            raise ValueError("مقدار اصلاح نمی‌تواند صفر باشد.")
        return v


class MoveOut(BaseModel):
    id: int
    material_id: int
    type: str
    qty: Num
    balance_after: Num
    ref_type: str | None
    ref_id: int | None
    unit_cost: int | None
    created_at: datetime
    created_by_name: str | None


class MovePage(BaseModel):
    items: list[MoveOut]
    total: int
    limit: int
    offset: int


class StockRow(BaseModel):
    material_id: int
    name: str
    unit: str
    min_stock: Num
    is_active: bool
    stock: Num
    reserved: Num
    available: Num
    below_min: bool


class StockPage(BaseModel):
    items: list[StockRow]
    total: int
    limit: int
    offset: int


class NeedLine(BaseModel):
    material_id: int
    material_name: str
    unit: str
    required: Num
    issued: Num
    remaining: Num
    stock: Num
    reserved_by_others: Num
    available: Num
    shortfall: Num


class NeedsOut(BaseModel):
    order_id: int
    status: str
    sufficient: bool
    has_reservation: bool
    lines: list[NeedLine]
