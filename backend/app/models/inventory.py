from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CommonMixin, Rial, in_values

MATERIAL_MOVE_TYPES = ("receipt", "issue", "adjust", "return")
PRODUCT_MOVE_TYPES = ("production_in", "delivery", "adjust")


class MaterialMove(CommonMixin, Base):
    """دفتر حرکات ماده؛ موجودی = جمع qty (مثبت ورود، منفی خروج)."""

    __tablename__ = "material_moves"
    __table_args__ = (
        in_values("type", MATERIAL_MOVE_TYPES, "type_valid"),
        CheckConstraint("qty <> 0", name="qty_nonzero"),
        CheckConstraint("type <> 'receipt' OR qty > 0", name="receipt_positive"),
        CheckConstraint("type <> 'issue' OR qty < 0", name="issue_negative"),
        Index("ix_material_moves_ref", "ref_type", "ref_id"),
    )

    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), index=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    type: Mapped[str] = mapped_column(String(20))
    ref_type: Mapped[str | None] = mapped_column(String(50))
    ref_id: Mapped[int | None] = mapped_column(Integer)
    unit_cost: Mapped[int | None] = mapped_column(Rial)


class MaterialReservation(CommonMixin, Base):
    """رزرو ماده برای یک سفارش؛ qty = مقدار هنوز حواله‌نشده که برای این سفارش نگه داشته شده است.

    موجودی قابل‌استفاده یک ماده = موجودی (جمع حرکات) − جمع رزروهای سفارش‌های دیگر.
    """

    __tablename__ = "material_reservations"
    __table_args__ = (
        UniqueConstraint("order_id", "material_id", name="uq_material_reservations_pair"),
        CheckConstraint("qty >= 0", name="qty_nonneg"),
    )

    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), index=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3))


class ProductMove(CommonMixin, Base):
    """دفتر حرکات محصول نهایی؛ موجودی = جمع qty."""

    __tablename__ = "product_moves"
    __table_args__ = (
        in_values("type", PRODUCT_MOVE_TYPES, "type_valid"),
        CheckConstraint("qty <> 0", name="qty_nonzero"),
        CheckConstraint("type <> 'production_in' OR qty > 0", name="production_in_positive"),
        CheckConstraint("type <> 'delivery' OR qty < 0", name="delivery_negative"),
        Index("ix_product_moves_ref", "ref_type", "ref_id"),
    )

    variant_id: Mapped[int] = mapped_column(ForeignKey("product_variants.id"), index=True)
    qty: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(20))
    ref_type: Mapped[str | None] = mapped_column(String(50))
    ref_id: Mapped[int | None] = mapped_column(Integer)
