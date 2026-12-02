"""catalog is_active (حذف نرم مشتری، تأمین‌کننده، محصول، ماده، تنوع)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0002'
down_revision: Union[str, None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ['customers', 'suppliers', 'products', 'materials', 'product_variants']


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False))


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_column(table, 'is_active')
