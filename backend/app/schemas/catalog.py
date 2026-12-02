import re
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, StringConstraints, field_validator

from app.core.text import normalize_digits

# مقدار اعشاری در JSON به‌صورت عدد برگردانده می‌شود (نه رشته)
Num = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Unit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
Size = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
Color = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Sku = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
MinStock = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=3)]
QtyPerUnit = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=4)]
WastePercent = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]

_PHONE = re.compile(r"[0-9+\-() ]{3,30}")

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _blank_to_none(value: str | None) -> str | None:
    return value or None


def _clean_phone(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    phone = normalize_digits(value.strip())
    if not _PHONE.fullmatch(phone):
        raise ValueError("شماره تلفن معتبر نیست.")
    return phone


class _PartyFields(_Strict):
    phone: str | None = Field(default=None, max_length=40)
    address: LongText | None = None

    _phone = field_validator("phone")(_clean_phone)
    _address = field_validator("address")(_blank_to_none)


class PartyCreate(_PartyFields):
    name: Name


class PartyUpdate(_PartyFields):
    """فقط فیلدهای ارسال‌شده تغییر می‌کنند."""

    name: Name | None = None
    is_active: bool | None = None


class PartyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    phone: str | None
    address: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class MaterialCreate(_Strict):
    name: Name
    unit: Unit
    min_stock: MinStock = Decimal("0")


class MaterialUpdate(_Strict):
    name: Name | None = None
    unit: Unit | None = None
    min_stock: MinStock | None = None
    is_active: bool | None = None


class MaterialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    unit: str
    min_stock: Num
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProductCreate(_Strict):
    name: Name
    description: LongText | None = None

    _description = field_validator("description")(_blank_to_none)


class ProductUpdate(_Strict):
    name: Name | None = None
    description: LongText | None = None
    is_active: bool | None = None

    _description = field_validator("description")(_blank_to_none)


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class VariantCreate(_Strict):
    size: Size
    color: Color
    sku: Sku


class VariantUpdate(_Strict):
    size: Size | None = None
    color: Color | None = None
    sku: Sku | None = None
    is_active: bool | None = None


class VariantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    size: str
    color: str
    sku: str
    is_active: bool


class BomCreate(_Strict):
    material_id: int
    qty_per_unit: QtyPerUnit
    waste_percent: WastePercent = Decimal("0")


class BomUpdate(_Strict):
    """ماده یک ردیف تغییر نمی‌کند؛ برای تغییر ماده، ردیف را حذف و دوباره ثبت کنید."""

    qty_per_unit: QtyPerUnit | None = None
    waste_percent: WastePercent | None = None


class BomItemOut(BaseModel):
    id: int
    product_id: int
    material_id: int
    material_name: str
    material_unit: str
    material_is_active: bool
    qty_per_unit: Num
    waste_percent: Num
