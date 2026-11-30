from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CommonMixin, Rial, in_values

LEAD_STATUSES = ("new", "following", "quoted", "converted", "lost")
QUOTE_STATUSES = ("draft", "sent", "accepted", "rejected", "converted")
CAMPAIGN_STATUSES = ("draft", "approved", "sent")


class Lead(CommonMixin, Base):
    __tablename__ = "leads"
    __table_args__ = (in_values("status", LEAD_STATUSES, "status_valid"),)

    source: Mapped[str | None] = mapped_column(String(100))
    contact: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), server_default="new", index=True)


class Quote(CommonMixin, Base):
    __tablename__ = "quotes"
    __table_args__ = (
        in_values("status", QUOTE_STATUSES, "status_valid"),
        CheckConstraint("total >= 0", name="total_nonneg"),
        CheckConstraint("lead_id IS NOT NULL OR customer_id IS NOT NULL", name="has_party"),
    )

    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id"), index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), index=True)
    total: Mapped[int] = mapped_column(Rial, server_default="0")
    status: Mapped[str] = mapped_column(String(20), server_default="draft", index=True)


class QuoteItem(CommonMixin, Base):
    __tablename__ = "quote_items"
    __table_args__ = (
        CheckConstraint("qty > 0", name="qty_positive"),
        CheckConstraint("unit_price >= 0", name="price_nonneg"),
    )

    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"), index=True)
    variant_id: Mapped[int] = mapped_column(ForeignKey("product_variants.id"), index=True)
    qty: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(BigInteger)


class Campaign(CommonMixin, Base):
    __tablename__ = "campaigns"
    __table_args__ = (in_values("status", CAMPAIGN_STATUSES, "status_valid"),)

    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), server_default="draft", index=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
