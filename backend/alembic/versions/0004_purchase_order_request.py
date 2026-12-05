"""اتصال سفارش خرید به درخواست خرید (هر درخواست حداکثر یک سفارش خرید)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-03 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('purchase_orders', sa.Column('request_id', sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f('fk_purchase_orders_request_id_purchase_requests'), 'purchase_orders', 'purchase_requests', ['request_id'], ['id']
    )
    op.create_unique_constraint(op.f('uq_purchase_orders_request_id'), 'purchase_orders', ['request_id'])


def downgrade() -> None:
    op.drop_constraint(op.f('uq_purchase_orders_request_id'), 'purchase_orders', type_='unique')
    op.drop_constraint(op.f('fk_purchase_orders_request_id_purchase_requests'), 'purchase_orders', type_='foreignkey')
    op.drop_column('purchase_orders', 'request_id')
