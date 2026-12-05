"""رزرو مواد برای سفارش‌ها + قفل دفتر حرکات (موجودی منفی ممنوع، فقط‌افزودنی)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0003'
down_revision: Union[str, None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'material_reservations',
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('material_id', sa.Integer(), nullable=False),
        sa.Column('qty', sa.Numeric(precision=14, scale=3), nullable=False),
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.CheckConstraint('qty >= 0', name=op.f('ck_material_reservations_qty_nonneg')),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_material_reservations_created_by_users'), use_alter=True),
        sa.ForeignKeyConstraint(['material_id'], ['materials.id'], name=op.f('fk_material_reservations_material_id_materials')),
        sa.ForeignKeyConstraint(['order_id'], ['orders.id'], name=op.f('fk_material_reservations_order_id_orders')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_material_reservations')),
        sa.UniqueConstraint('order_id', 'material_id', name='uq_material_reservations_pair'),
    )
    op.create_index(op.f('ix_material_reservations_order_id'), 'material_reservations', ['order_id'], unique=False)
    op.create_index(op.f('ix_material_reservations_material_id'), 'material_reservations', ['material_id'], unique=False)

    # پشتیبان پایگاه‌داده: موجودی هیچ ماده/نوع محصولی با درج حرکت منفی نمی‌شود
    op.execute("""
        CREATE FUNCTION material_stock_nonneg() RETURNS trigger AS $$
        BEGIN
            IF (SELECT COALESCE(SUM(qty), 0) FROM material_moves WHERE material_id = NEW.material_id) < 0 THEN
                RAISE EXCEPTION 'negative_stock' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE FUNCTION product_stock_nonneg() RETURNS trigger AS $$
        BEGIN
            IF (SELECT COALESCE(SUM(qty), 0) FROM product_moves WHERE variant_id = NEW.variant_id) < 0 THEN
                RAISE EXCEPTION 'negative_stock' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$ LANGUAGE plpgsql
    """)
    # دفتر حرکات فقط‌افزودنی است: ویرایش و حذف ممنوع (اصلاح فقط با حرکت جدید)
    op.execute("""
        CREATE FUNCTION ledger_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'ledger_append_only' USING ERRCODE = '23514';
        END $$ LANGUAGE plpgsql
    """)
    for table, fn in (('material_moves', 'material_stock_nonneg'), ('product_moves', 'product_stock_nonneg')):
        op.execute(f"CREATE TRIGGER trg_{table}_nonneg AFTER INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION {fn}()")
        op.execute(f"CREATE TRIGGER trg_{table}_append_only BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION ledger_append_only()")


def downgrade() -> None:
    for table in ('material_moves', 'product_moves'):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_append_only ON {table}")
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_nonneg ON {table}")
    op.execute("DROP FUNCTION IF EXISTS ledger_append_only()")
    op.execute("DROP FUNCTION IF EXISTS product_stock_nonneg()")
    op.execute("DROP FUNCTION IF EXISTS material_stock_nonneg()")
    op.drop_index(op.f('ix_material_reservations_material_id'), table_name='material_reservations')
    op.drop_index(op.f('ix_material_reservations_order_id'), table_name='material_reservations')
    op.drop_table('material_reservations')
