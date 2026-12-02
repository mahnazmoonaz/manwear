from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CommonMixin


class Customer(CommonMixin, Base):
    __tablename__ = "customers"

    name: Mapped[str] = mapped_column(String(150), index=True)
    phone: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class Supplier(CommonMixin, Base):
    __tablename__ = "suppliers"

    name: Mapped[str] = mapped_column(String(150), index=True)
    phone: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class Product(CommonMixin, Base):
    __tablename__ = "products"

    name: Mapped[str] = mapped_column(String(150), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class Material(CommonMixin, Base):
    __tablename__ = "materials"
    __table_args__ = (CheckConstraint("min_stock >= 0", name="min_stock_nonneg"),)

    name: Mapped[str] = mapped_column(String(150), index=True)
    unit: Mapped[str] = mapped_column(String(30))
    min_stock: Mapped[Decimal] = mapped_column(Numeric(14, 3), server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class ProductVariant(CommonMixin, Base):
    __tablename__ = "product_variants"
    __table_args__ = (
        UniqueConstraint("product_id", "size", "color", name="uq_product_variants_combo"),
    )

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    size: Mapped[str] = mapped_column(String(20))
    color: Mapped[str] = mapped_column(String(50))
    sku: Mapped[str] = mapped_column(String(80), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class BomItem(CommonMixin, Base):
    __tablename__ = "bom_items"
    __table_args__ = (
        UniqueConstraint("product_id", "material_id", name="uq_bom_items_pair"),
        CheckConstraint("qty_per_unit > 0", name="qty_positive"),
        CheckConstraint("waste_percent >= 0 AND waste_percent <= 100", name="waste_range"),
    )

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), index=True)
    qty_per_unit: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    waste_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default="0")
