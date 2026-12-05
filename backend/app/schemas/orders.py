from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.orders import ORDER_STATUSES
from app.schemas.catalog import LongText

Qty = Annotated[int, Field(ge=1, le=1_000_000)]
# مبلغ‌ها عدد صحیح به ریال
UnitPrice = Annotated[int, Field(gt=0, le=10**13)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]

__all__ = ["ORDER_STATUSES"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrderItemIn(_Strict):
    variant_id: int
    qty: Qty
    unit_price: UnitPrice


class OrderCreate(_Strict):
    customer_id: int
    due_date: date
    note: LongText | None = None
    items: list[OrderItemIn] = Field(min_length=1, max_length=200)


class OrderUpdate(_Strict):
    """فقط سفارش پیش‌نویس؛ فقط فیلدهای ارسال‌شده تغییر می‌کنند. items در صورت ارسال کل اقلام را جایگزین می‌کند."""

    customer_id: int | None = None
    due_date: date | None = None
    note: LongText | None = None
    items: list[OrderItemIn] | None = Field(default=None, min_length=1, max_length=200)


class ApproveItem(_Strict):
    item_id: int
    unit_price: UnitPrice


class OrderApprove(_Strict):
    """تأیید می‌تواند قیمت نهایی (تخفیف) اقلام و تاریخ تحویل را اصلاح کند؛ اگر چیزی نیاید همان مقادیر تأیید می‌شود."""

    due_date: date | None = None
    items: list[ApproveItem] | None = None


class OrderCancel(_Strict):
    reason: Reason


class OrderRow(BaseModel):
    id: int
    customer_id: int
    customer_name: str
    status: str
    due_date: date | None
    total_price: int
    items_count: int
    created_at: datetime


class OrderItemOut(BaseModel):
    id: int
    variant_id: int
    product_id: int
    product_name: str
    sku: str
    size: str
    color: str
    qty: int
    unit_price: int
    line_total: int


class DeliverLine(BaseModel):
    variant_id: int
    product_name: str
    sku: str
    size: str
    color: str
    qty: int
    ordered_qty: int
    unit_price: int
    amount: int


class DeliverIn(_Strict):
    """مبلغ دریافتی هنگام تحویل اختیاری است (صفر = تحویل نسیه)."""

    received_amount: Annotated[int, Field(ge=0, le=10**13)] = 0
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class PaymentIn(_Strict):
    amount: Annotated[int, Field(gt=0, le=10**13)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class OrderDetail(BaseModel):
    id: int
    customer_id: int
    customer_name: str
    status: str
    due_date: date | None
    total_price: int
    price_approved_by: int | None
    price_approved_at: datetime | None
    note: str | None
    created_at: datetime
    created_by: int | None
    delivered_at: datetime | None = None
    items: list[OrderItemOut]
    # محصول آمادهٔ تحویل (فقط در وضعیت ready) و مبلغ‌ها (در وضعیت delivered/closed)
    to_deliver: list[DeliverLine] = []
    delivered_amount: int | None = None
    received_amount: int | None = None
    balance: int | None = None
    # عملیات مجاز برای کاربر فعلی در وضعیت فعلی: edit | submit | approve | cancel
    actions: list[str]
    next_statuses: list[str]


class OrderPage(BaseModel):
    items: list[OrderRow]
    total: int
    limit: int
    offset: int
