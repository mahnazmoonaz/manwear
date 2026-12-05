from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CommonMixin, Rial, in_values

ORDER_STATUSES = (
    "draft", "pending_approval", "approved", "materials_check", "waiting_purchase",
    "materials_allocated", "in_production", "qc", "rework", "ready", "delivered",
    "closed", "cancelled",
)


class Order(CommonMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        in_values("status", ORDER_STATUSES, "status_valid"),
        CheckConstraint("total_price >= 0", name="total_nonneg"),
    )

    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), server_default="draft", index=True)
    due_date: Mapped[date | None] = mapped_column(Date, index=True)
    total_price: Mapped[int] = mapped_column(Rial, server_default="0")
    price_approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    price_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # زمان تحویل (UTC)؛ مبنای محاسبهٔ فروش در گزارش‌ها
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    note: Mapped[str | None] = mapped_column(Text)


class OrderItem(CommonMixin, Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("qty > 0", name="qty_positive"),
        CheckConstraint("unit_price >= 0", name="price_nonneg"),
    )

    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    variant_id: Mapped[int] = mapped_column(ForeignKey("product_variants.id"), index=True)
    qty: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(BigInteger)
