from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CommonMixin, Rial, in_values

PURCHASE_STATUSES = ("requested", "approved", "partially_received", "received", "payable_recorded")


class PurchaseRequest(CommonMixin, Base):
    __tablename__ = "purchase_requests"
    __table_args__ = (in_values("status", PURCHASE_STATUSES, "status_valid"),)

    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), server_default="requested", index=True)


class PurchaseRequestItem(CommonMixin, Base):
    __tablename__ = "purchase_request_items"
    __table_args__ = (CheckConstraint("qty > 0", name="qty_positive"),)

    request_id: Mapped[int] = mapped_column(ForeignKey("purchase_requests.id"), index=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), index=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3))


class PurchaseOrder(CommonMixin, Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (in_values("status", PURCHASE_STATUSES, "status_valid"),)

    # هر درخواست خرید حداکثر یک سفارش خرید دارد (همهٔ اقلام از یک تأمین‌کننده)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_requests.id"), unique=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), server_default="requested", index=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PurchaseOrderItem(CommonMixin, Base):
    __tablename__ = "purchase_order_items"
    __table_args__ = (
        CheckConstraint("qty > 0", name="qty_positive"),
        CheckConstraint("unit_price >= 0", name="price_nonneg"),
        CheckConstraint("received_qty >= 0 AND received_qty <= qty", name="received_range"),
    )

    purchase_order_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"), index=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), index=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    unit_price: Mapped[int] = mapped_column(Rial)
    received_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), server_default="0")
