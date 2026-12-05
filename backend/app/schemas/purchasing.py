from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.catalog import Num

PosQty = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]
UnitPrice = Annotated[int, Field(gt=0, le=10**13)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RequestCreate(_Strict):
    order_id: int


class PoItemIn(_Strict):
    material_id: int
    unit_price: UnitPrice  # ریال به‌ازای هر واحد
    qty: PosQty | None = None  # پیش‌فرض: مقدار درخواست؛ نمی‌تواند کمتر از آن باشد


class PurchaseOrderCreate(_Strict):
    request_id: int
    supplier_id: int
    items: list[PoItemIn] = Field(min_length=1, max_length=100)


class ReceiveLineIn(_Strict):
    item_id: int
    qty: PosQty


class ReceiveIn(_Strict):
    items: list[ReceiveLineIn] = Field(min_length=1, max_length=100)


class RequestItemOut(BaseModel):
    material_id: int
    material_name: str
    unit: str
    qty: Num


class RequestOut(BaseModel):
    id: int
    order_id: int | None
    status: str
    created_at: datetime
    purchase_order_id: int | None
    items: list[RequestItemOut]


class RequestPage(BaseModel):
    items: list[RequestOut]
    total: int
    limit: int
    offset: int


class PoItemOut(BaseModel):
    id: int
    material_id: int
    material_name: str
    unit: str
    qty: Num
    unit_price: int
    received_qty: Num
    remaining_qty: Num
    line_total: int


class PurchaseOrderOut(BaseModel):
    id: int
    request_id: int | None
    order_id: int | None
    supplier_id: int
    supplier_name: str
    status: str
    approved_by: int | None
    approved_at: datetime | None
    created_at: datetime
    total_amount: int
    received_amount: int
    items: list[PoItemOut]
    # عملیات مجاز برای کاربر فعلی: approve | receive
    actions: list[str]


class PurchaseOrderRow(BaseModel):
    id: int
    request_id: int | None
    order_id: int | None
    supplier_name: str
    status: str
    total_amount: int
    items_count: int
    received_items_count: int
    created_at: datetime


class PurchaseOrderPage(BaseModel):
    items: list[PurchaseOrderRow]
    total: int
    limit: int
    offset: int
