"""تکلیف قطعات معیوب پس از کنترل کیفیت (دوباره‌کاری، پذیرش، رد)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-04 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0005'
down_revision: Union[str, None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'production_dispositions',
        sa.Column('run_id', sa.Integer(), nullable=False),
        sa.Column('check_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('step_id', sa.Integer(), nullable=True),
        sa.Column('qty', sa.Integer(), nullable=False),
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.CheckConstraint("kind IN ('rework', 'accept', 'reject')", name=op.f('ck_production_dispositions_kind_valid')),
        sa.CheckConstraint('qty > 0', name=op.f('ck_production_dispositions_qty_positive')),
        sa.CheckConstraint(
            "(kind = 'rework' AND step_id IS NOT NULL) OR (kind <> 'rework' AND step_id IS NULL)",
            name=op.f('ck_production_dispositions_shape_valid'),
        ),
        sa.ForeignKeyConstraint(['check_id'], ['quality_checks.id'], name=op.f('fk_production_dispositions_check_id_quality_checks')),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_production_dispositions_created_by_users'), use_alter=True),
        sa.ForeignKeyConstraint(['run_id'], ['production_runs.id'], name=op.f('fk_production_dispositions_run_id_production_runs')),
        sa.ForeignKeyConstraint(['step_id'], ['production_steps.id'], name=op.f('fk_production_dispositions_step_id_production_steps')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_production_dispositions')),
    )
    op.create_index(op.f('ix_production_dispositions_run_id'), 'production_dispositions', ['run_id'], unique=False)
    op.create_index(op.f('ix_production_dispositions_check_id'), 'production_dispositions', ['check_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_production_dispositions_check_id'), table_name='production_dispositions')
    op.drop_index(op.f('ix_production_dispositions_run_id'), table_name='production_dispositions')
    op.drop_table('production_dispositions')
