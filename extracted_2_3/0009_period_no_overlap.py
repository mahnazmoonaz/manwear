"""دوره‌های حسابداری هم‌پوشانی ندارند (پشتیبان پایگاه‌داده برای کنترل سرویس)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-14 00:00:00
"""
from typing import Sequence, Union

from alembic import op

revision: str = '0009'
down_revision: Union[str, None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE accounting_periods ADD CONSTRAINT ex_accounting_periods_no_overlap "
        "EXCLUDE USING gist (daterange(start_date, end_date, '[]') WITH &&)"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE accounting_periods DROP CONSTRAINT IF EXISTS ex_accounting_periods_no_overlap")
