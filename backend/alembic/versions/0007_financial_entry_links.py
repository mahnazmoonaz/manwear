"""اسناد معکوس و جایگزین در سندهای مالی (ابطال و اصلاح بدون حذف)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-07 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0007'
down_revision: Union[str, None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for column in ('reversal_of_id', 'replaces_id'):
        op.add_column('financial_entries', sa.Column(column, sa.Integer(), nullable=True))
        op.create_foreign_key(
            op.f(f'fk_financial_entries_{column}_financial_entries'), 'financial_entries', 'financial_entries', [column], ['id']
        )
        op.create_unique_constraint(op.f(f'uq_financial_entries_{column}'), 'financial_entries', [column])


def downgrade() -> None:
    for column in ('replaces_id', 'reversal_of_id'):
        op.drop_constraint(op.f(f'uq_financial_entries_{column}'), 'financial_entries', type_='unique')
        op.drop_constraint(op.f(f'fk_financial_entries_{column}_financial_entries'), 'financial_entries', type_='foreignkey')
        op.drop_column('financial_entries', column)
