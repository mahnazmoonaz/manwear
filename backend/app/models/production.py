from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CommonMixin, in_values

RUN_STATUSES = ("in_progress", "qc", "rework", "completed", "cancelled")
QC_RESULTS = ("pass", "fail")
QC_DECISIONS = ("rework", "accept", "reject")
DISPOSITION_KINDS = QC_DECISIONS


class ProductionStep(CommonMixin, Base):
    __tablename__ = "production_steps"
    __table_args__ = (CheckConstraint("seq > 0", name="seq_positive"),)

    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    seq: Mapped[int] = mapped_column(Integer, unique=True)


class ProductionRun(CommonMixin, Base):
    __tablename__ = "production_runs"
    __table_args__ = (in_values("status", RUN_STATUSES, "status_valid"),)

    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), server_default="in_progress", index=True)


class ProductionLog(CommonMixin, Base):
    __tablename__ = "production_logs"
    __table_args__ = (
        CheckConstraint("good_qty >= 0", name="good_nonneg"),
        CheckConstraint("defective_qty >= 0", name="defective_nonneg"),
        CheckConstraint("scrap_qty >= 0", name="scrap_nonneg"),
    )

    run_id: Mapped[int] = mapped_column(ForeignKey("production_runs.id"), index=True)
    step_id: Mapped[int] = mapped_column(ForeignKey("production_steps.id"), index=True)
    good_qty: Mapped[int] = mapped_column(Integer, server_default="0")
    defective_qty: Mapped[int] = mapped_column(Integer, server_default="0")
    scrap_qty: Mapped[int] = mapped_column(Integer, server_default="0")
    operator_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class QualityCheck(CommonMixin, Base):
    __tablename__ = "quality_checks"
    __table_args__ = (
        in_values("result", QC_RESULTS, "result_valid"),
        CheckConstraint(
            "decision IS NULL OR decision IN ('rework', 'accept', 'reject')", name="decision_valid"
        ),
    )

    run_id: Mapped[int] = mapped_column(ForeignKey("production_runs.id"), index=True)
    result: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str | None] = mapped_column(Text)
    decision: Mapped[str | None] = mapped_column(String(10))
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class ProductionDisposition(CommonMixin, Base):
    """تکلیف قطعات معیوب بر اساس تصمیم کیفیت (quality.decide).

    rework: بازگشت به یک مرحلهٔ تولید (step_id الزامی)؛ accept: پذیرش با عیب؛ reject: رد (ضایعات).
    قطعات معیوب باقی‌مانده = جمع معیوب‌های ثبت‌شده − جمع این رکوردها.
    """

    __tablename__ = "production_dispositions"
    __table_args__ = (
        in_values("kind", DISPOSITION_KINDS, "kind_valid"),
        CheckConstraint("qty > 0", name="qty_positive"),
        CheckConstraint(
            "(kind = 'rework' AND step_id IS NOT NULL) OR (kind <> 'rework' AND step_id IS NULL)", name="shape_valid"
        ),
    )

    run_id: Mapped[int] = mapped_column(ForeignKey("production_runs.id"), index=True)
    check_id: Mapped[int] = mapped_column(ForeignKey("quality_checks.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    step_id: Mapped[int | None] = mapped_column(ForeignKey("production_steps.id"))
    qty: Mapped[int] = mapped_column(Integer)
