"""زمان تحویل سفارش (مبنای گزارش فروش)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-05 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0006'
down_revision: Union[str, None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('orders', sa.Column('delivered_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f('ix_orders_delivered_at'), 'orders', ['delivered_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_orders_delivered_at'), table_name='orders')
    op.drop_column('orders', 'delivered_at')
