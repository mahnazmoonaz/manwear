from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Integer, MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

# نام‌گذاری ثابت محدودیت‌ها تا مهاجرت‌های Alembic پایدار بمانند
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# مبالغ همیشه BIGINT و به ریال
Rial = BigInteger


class CommonMixin:
    """فیلدهای مشترک همه جداول: id، created_at، updated_at، created_by."""

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    @declared_attr
    def created_by(cls) -> Mapped[int | None]:
        return mapped_column(
            Integer, ForeignKey("users.id", use_alter=True), nullable=True
        )


def in_values(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    """CHECK برای ستون‌های وضعیت/نوع (به‌جای enum بومی تا مهاجرت ساده بماند)."""
    quoted = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({quoted})", name=name)
