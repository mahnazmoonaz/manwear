from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.catalog import LongText

LeadStatus = Literal["new", "following", "quoted", "converted", "lost"]
QuoteStatus = Literal["draft", "sent", "accepted", "rejected", "converted"]
CampaignStatus = Literal["draft", "approved", "sent"]

Contact = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Source = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Qty = Annotated[int, Field(ge=1, le=1_000_000)]
UnitPrice = Annotated[int, Field(gt=0, le=10**13)]
CampaignText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=5000)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page(BaseModel):
    total: int
    limit: int
    offset: int


# ---------- سرنخ ----------

class LeadCreate(_Strict):
    contact: Contact
    source: Source | None = None


class LeadUpdate(_Strict):
    contact: Contact | None = None
    source: Source | None = None


class LeadStatusIn(_Strict):
    status: Literal["new", "following", "quoted", "lost"]


class LeadOut(BaseModel):
    id: int
    contact: str
    source: str | None
    status: LeadStatus
    created_at: datetime


class LeadPage(Page):
    items: list[LeadOut]


# ---------- پیش‌فاکتور ----------

class QuoteItemIn(_Strict):
    variant_id: int
    qty: Qty
    unit_price: UnitPrice


class QuoteCreate(_Strict):
    lead_id: int | None = None
    customer_id: int | None = None
    items: list[QuoteItemIn] = Field(min_length=1, max_length=200)


class QuoteUpdate(_Strict):
    """فقط پیش‌نویس؛ items در صورت ارسال کل اقلام را جایگزین می‌کند."""

    items: list[QuoteItemIn] = Field(min_length=1, max_length=200)


class QuoteConvertIn(_Strict):
    due_date: date
    customer_id: int | None = None  # الزامی اگر پیش‌فاکتور مشتری ندارد (فقط سرنخ دارد)
    note: LongText | None = None


class QuoteItemOut(BaseModel):
    id: int
    variant_id: int
    product_name: str
    sku: str
    size: str
    color: str
    qty: int
    unit_price: int
    line_total: int


class QuoteRow(BaseModel):
    id: int
    lead_id: int | None
    customer_id: int | None
    party_name: str
    total: int
    status: QuoteStatus
    created_at: datetime


class QuotePage(Page):
    items: list[QuoteRow]


class QuoteDetail(QuoteRow):
    items: list[QuoteItemOut]
    actions: list[str]


class QuoteConvertOut(BaseModel):
    quote: QuoteDetail
    order_id: int


# ---------- کمپین ----------

class CampaignCreate(_Strict):
    content: CampaignText


class CampaignUpdate(_Strict):
    content: CampaignText


class CampaignOut(BaseModel):
    id: int
    content: str
    status: CampaignStatus
    approved_by: int | None
    created_at: datetime


class CampaignPage(Page):
    items: list[CampaignOut]


# ---------- تحلیل فروش ----------

class TopProduct(BaseModel):
    product_name: str
    qty: int
    amount: int


class RepeatCustomer(BaseModel):
    customer_id: int
    customer_name: str
    orders_count: int
    amount: int


class FunnelRow(BaseModel):
    key: str
    count: int


class SalesAnalysis(BaseModel):
    date_from: date
    date_to: date
    top_products: list[TopProduct]
    repeat_customers: list[RepeatCustomer]
    leads_total: int
    leads_by_status: list[FunnelRow]
    leads_by_source: list[FunnelRow]
    lead_conversion_rate: float | None
