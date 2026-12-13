"""بهای تمام‌شده: مبنای سربار، بهای ثابت‌شدهٔ سفارش و مجوز ویرایش پارامترها

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-11 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0008'
down_revision: Union[str, None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cost_params', sa.Column('base', sa.String(length=10), nullable=True))
    op.execute("UPDATE cost_params SET base = 'labor' WHERE kind = 'overhead_percent' AND base IS NULL")
    op.drop_constraint(op.f('ck_cost_params_shape_valid'), 'cost_params', type_='check')
    op.create_check_constraint(
        op.f('ck_cost_params_shape_valid'), 'cost_params',
        "(kind = 'labor_rate' AND step_id IS NOT NULL AND amount IS NOT NULL AND amount >= 0 AND base IS NULL)"
        " OR (kind = 'overhead_percent' AND step_id IS NULL AND percent IS NOT NULL AND percent >= 0"
        " AND base IN ('labor', 'materials'))",
    )
    op.create_table(
        'order_costs',
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('materials_cost', sa.BigInteger(), nullable=False),
        sa.Column('labor_cost', sa.BigInteger(), nullable=False),
        sa.Column('overhead_cost', sa.BigInteger(), nullable=False),
        sa.Column('total_cost', sa.BigInteger(), nullable=False),
        sa.Column('delivered_qty', sa.Integer(), nullable=False),
        sa.Column('unit_cost', sa.BigInteger(), nullable=True),
        sa.Column('details', sa.JSON(), nullable=False),
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_order_costs_created_by_users'), use_alter=True),
        sa.ForeignKeyConstraint(['order_id'], ['orders.id'], name=op.f('fk_order_costs_order_id_orders')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_order_costs')),
        sa.UniqueConstraint('order_id', name=op.f('uq_order_costs_order_id')),
    )
    # مجوز جدید برای ادمین و مدیر (seed هم همین را اضافه می‌کند؛ اینجا برای دیتابیس‌های موجود است)
    op.execute("""
        INSERT INTO permissions (code, description) VALUES ('costing:edit', 'ویرایش پارامترهای بهای تمام‌شده')
        ON CONFLICT (code) DO NOTHING
    """)
    op.execute("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r, permissions p
        WHERE r.name IN ('admin', 'manager') AND p.code = 'costing:edit'
        AND NOT EXISTS (SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_id = p.id)
    """)


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code = 'costing:edit')")
    op.execute("DELETE FROM permissions WHERE code = 'costing:edit'")
    op.drop_table('order_costs')
    op.drop_constraint(op.f('ck_cost_params_shape_valid'), 'cost_params', type_='check')
    op.create_check_constraint(
        op.f('ck_cost_params_shape_valid'), 'cost_params',
        "(kind = 'labor_rate' AND step_id IS NOT NULL AND amount IS NOT NULL AND amount >= 0)"
        " OR (kind = 'overhead_percent' AND step_id IS NULL AND percent IS NOT NULL AND percent >= 0)",
    )
    op.drop_column('cost_params', 'base')
