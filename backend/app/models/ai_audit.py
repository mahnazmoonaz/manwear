from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CommonMixin, in_values

SUGGESTION_KINDS = ("reorder", "delay_risk", "anomaly", "priority", "summary", "marketing_text")
SUGGESTION_STATUSES = ("proposed", "approved", "rejected", "modified", "expired")


class AiSuggestion(CommonMixin, Base):
    __tablename__ = "ai_suggestions"
    __table_args__ = (
        in_values("kind", SUGGESTION_KINDS, "kind_valid"),
        in_values("status", SUGGESTION_STATUSES, "status_valid"),
    )

    kind: Mapped[str] = mapped_column(String(30), index=True)
    payload: Mapped[dict] = mapped_column(JSONB)
    evidence: Mapped[list | dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), server_default="proposed", index=True)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    model: Mapped[str | None] = mapped_column(String(100))


class AuditLog(Base):
    """فقط‌افزودنی: UPDATE/DELETE/TRUNCATE در مهاجرت با trigger مسدود می‌شود.

    ستون‌های updated_at و created_by ندارد: `at` و `user_id` همان نقش را دارند
    و ردیف هرگز تغییر نمی‌کند.
    """

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_entity", "entity", "entity_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    action: Mapped[str] = mapped_column(String(100))
    entity: Mapped[str] = mapped_column(String(100))
    entity_id: Mapped[int | None] = mapped_column(Integer)
    before: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    result: Mapped[str] = mapped_column(String(30))
    ip: Mapped[str | None] = mapped_column(String(45))
