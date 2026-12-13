from datetime import date
from decimal import Decimal

from sqlalchemy import JSON, CheckConstraint, Date, ForeignKey, Index, Integer, Numeric, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CommonMixin, Rial, in_values

ENTRY_TYPES = ("income", "expense", "payment", "receipt")
ENTRY_STATUSES = ("draft", "approved", "void")
PERIOD_STATUSES = ("open", "closed")
COST_PARAM_KINDS = ("labor_rate", "overhead_percent")
OVERHEAD_BASES = ("labor", "materials")


class FinancialEntry(CommonMixin, Base):
    __tablename__ = "financial_entries"
    __table_args__ = (
        in_values("type", ENTRY_TYPES, "type_valid"),
        in_values("status", ENTRY_STATUSES, "status_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    type: Mapped[str] = mapped_column(String(20))
    amount: Mapped[int] = mapped_column(Rial)
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), index=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), server_default="draft", index=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # سند معکوس: به سند اصلی اشاره می‌کند؛ اثرش در مانده‌ها منفی است (ابطال بدون حذف)
    reversal_of_id: Mapped[int | None] = mapped_column(ForeignKey("financial_entries.id"), unique=True)
    # سند اصلاح‌شده: سندِ جدیدی که جای سند ابطال‌شده می‌نشیند
    replaces_id: Mapped[int | None] = mapped_column(ForeignKey("financial_entries.id"), unique=True)


class AccountingPeriod(CommonMixin, Base):
    __tablename__ = "accounting_periods"
    __table_args__ = (
        in_values("status", PERIOD_STATUSES, "status_valid"),
        CheckConstraint("end_date >= start_date", name="range_valid"),
    )

    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), server_default="open")


class CostParam(CommonMixin, Base):
    """پارامترهای بهای تمام‌شده: دستمزد هر مرحله (ریال) یا درصد سربار."""

    __tablename__ = "cost_params"
    __table_args__ = (
        in_values("kind", COST_PARAM_KINDS, "kind_valid"),
        CheckConstraint(
            "(kind = 'labor_rate' AND step_id IS NOT NULL AND amount IS NOT NULL AND amount >= 0 AND base IS NULL)"
            " OR (kind = 'overhead_percent' AND step_id IS NULL AND percent IS NOT NULL AND percent >= 0"
            " AND base IN ('labor', 'materials'))",
            name="shape_valid",
        ),
        Index("uq_cost_params_kind_step", "kind", "step_id", unique=True),
        # فقط یک ردیف درصد سربار (step_id آن NULL است و unique بالا آن را نمی‌گیرد)
        Index(
            "uq_cost_params_single_overhead", "kind", unique=True,
            postgresql_where=text("kind = 'overhead_percent'"),
        ),
    )

    kind: Mapped[str] = mapped_column(String(30))
    step_id: Mapped[int | None] = mapped_column(ForeignKey("production_steps.id"))
    amount: Mapped[int | None] = mapped_column(Rial)
    percent: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    # مبنای سربار: درصد از دستمزد (labor) یا از مواد (materials)؛ فقط برای ردیف سربار
    base: Mapped[str | None] = mapped_column(String(10))


class OrderCost(CommonMixin, Base):
    """بهای تمام‌شدهٔ ثابت‌شدهٔ یک سفارش در لحظهٔ تحویل (با تغییر نرخ‌ها بعداً عوض نمی‌شود)."""

    __tablename__ = "order_costs"

    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True)
    materials_cost: Mapped[int] = mapped_column(Rial)
    labor_cost: Mapped[int] = mapped_column(Rial)
    overhead_cost: Mapped[int] = mapped_column(Rial)
    total_cost: Mapped[int] = mapped_column(Rial)
    delivered_qty: Mapped[int] = mapped_column(Integer)
    unit_cost: Mapped[int | None] = mapped_column(Rial)
    details: Mapped[dict] = mapped_column(JSON)
