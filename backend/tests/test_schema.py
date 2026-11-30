import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

SPEC_TABLES = {
    "users", "roles", "permissions", "role_permissions", "customers", "suppliers", "products",
    "materials", "product_variants", "bom_items", "orders", "order_items", "material_moves",
    "product_moves", "purchase_requests", "purchase_request_items", "purchase_orders",
    "purchase_order_items", "production_steps", "production_runs", "production_logs",
    "quality_checks", "financial_entries", "accounting_periods", "cost_params", "leads",
    "quotes", "campaigns", "ai_suggestions", "audit_log",
}


def rejected(session, sql: str, params: dict | None = None) -> bool:
    """True اگر دیتابیس دستور را رد کند (در savepoint تا جلسه سالم بماند)."""
    try:
        with session.begin_nested():
            session.execute(text(sql), params or {})
    except DBAPIError:
        return True
    return False


@pytest.fixture
def base_rows(session):
    """حداقل ردیف‌های لازم: مشتری، محصول، تنوع، ماده."""
    ids = {}
    ids["customer"] = session.execute(text("INSERT INTO customers(name) VALUES ('مشتری') RETURNING id")).scalar()
    ids["product"] = session.execute(text("INSERT INTO products(name) VALUES ('کت') RETURNING id")).scalar()
    ids["variant"] = session.execute(
        text("INSERT INTO product_variants(product_id,size,color,sku) VALUES (:p,'L','مشکی','SKU-1') RETURNING id"),
        {"p": ids["product"]},
    ).scalar()
    ids["material"] = session.execute(
        text("INSERT INTO materials(name,unit) VALUES ('پارچه','متر') RETURNING id")
    ).scalar()
    ids["order"] = session.execute(
        text("INSERT INTO orders(customer_id) VALUES (:c) RETURNING id"), {"c": ids["customer"]}
    ).scalar()
    return ids


def test_all_spec_tables_exist(session):
    rows = session.execute(
        text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
    ).scalars()
    missing = SPEC_TABLES - set(rows)
    assert not missing, f"جدول‌های ناموجود: {missing}"


def test_common_columns_on_every_table_except_audit_log(session):
    for table in SPEC_TABLES - {"audit_log"}:
        cols = set(
            session.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name=:t"),
                {"t": table},
            ).scalars()
        )
        assert {"id", "created_at", "updated_at", "created_by"} <= cols, table


def test_money_columns_are_bigint_and_timestamps_are_timezone_aware(session):
    money = ["total_price", "unit_price", "amount", "unit_cost", "total"]
    rows = session.execute(
        text(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema='public' AND column_name = ANY(:names)"
        ),
        {"names": money},
    ).all()
    assert rows
    assert all(r.data_type == "bigint" for r in rows), rows
    ts = session.execute(
        text(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema='public' "
            "AND data_type = 'timestamp without time zone'"
        )
    ).all()
    assert not ts, f"زمان بدون منطقه: {ts}"


def test_bom_duplicate_material_and_non_positive_qty_rejected(session, base_rows):
    ok = "INSERT INTO bom_items(product_id,material_id,qty_per_unit,waste_percent) VALUES (:p,:m,:q,:w)"
    args = {"p": base_rows["product"], "m": base_rows["material"], "q": 1.5, "w": 5}
    session.execute(text(ok), args)
    assert rejected(session, ok, args)  # ماده تکراری
    other = session.execute(text("INSERT INTO materials(name,unit) VALUES ('دکمه','عدد') RETURNING id")).scalar()
    assert rejected(session, ok, {**args, "m": other, "q": 0})
    assert rejected(session, ok, {**args, "m": other, "w": 101})


def test_non_negative_rules(session, base_rows):
    assert rejected(session, "INSERT INTO materials(name,unit,min_stock) VALUES ('x','m',-1)")
    item = "INSERT INTO order_items(order_id,variant_id,qty,unit_price) VALUES (:o,:v,:q,:p)"
    a = {"o": base_rows["order"], "v": base_rows["variant"], "q": 1, "p": 100}
    session.execute(text(item), a)
    assert rejected(session, item, {**a, "q": 0})
    assert rejected(session, item, {**a, "p": -1})
    assert rejected(session, "UPDATE orders SET total_price=-5 WHERE id=:o", {"o": base_rows["order"]})
    log = "INSERT INTO production_logs(run_id,step_id,good_qty,defective_qty,scrap_qty) VALUES (:r,:s,:g,0,0)"
    run = session.execute(text("INSERT INTO production_runs(order_id) VALUES (:o) RETURNING id"), {"o": base_rows["order"]}).scalar()
    step = session.execute(text("INSERT INTO production_steps(code,name,seq) VALUES ('t','t',99) RETURNING id")).scalar()
    assert not rejected(session, log, {"r": run, "s": step, "g": 3})
    assert rejected(session, log, {"r": run, "s": step, "g": -1})


def test_move_direction_rules(session, base_rows):
    sql = "INSERT INTO material_moves(material_id,qty,type) VALUES (:m,:q,:t)"
    m = base_rows["material"]
    assert not rejected(session, sql, {"m": m, "q": 10, "t": "receipt"})
    assert not rejected(session, sql, {"m": m, "q": -4, "t": "issue"})
    assert rejected(session, sql, {"m": m, "q": -4, "t": "receipt"})
    assert rejected(session, sql, {"m": m, "q": 4, "t": "issue"})
    assert rejected(session, sql, {"m": m, "q": 0, "t": "adjust"})
    assert rejected(session, sql, {"m": m, "q": 1, "t": "bogus"})
    p = "INSERT INTO product_moves(variant_id,qty,type) VALUES (:v,:q,:t)"
    v = base_rows["variant"]
    assert not rejected(session, p, {"v": v, "q": 5, "t": "production_in"})
    assert rejected(session, p, {"v": v, "q": 5, "t": "delivery"})


def test_purchase_received_cannot_exceed_ordered(session, base_rows):
    supplier = session.execute(text("INSERT INTO suppliers(name) VALUES ('تأمین') RETURNING id")).scalar()
    po = session.execute(text("INSERT INTO purchase_orders(supplier_id) VALUES (:s) RETURNING id"), {"s": supplier}).scalar()
    sql = "INSERT INTO purchase_order_items(purchase_order_id,material_id,qty,unit_price,received_qty) VALUES (:p,:m,10,500,:r)"
    a = {"p": po, "m": base_rows["material"]}
    assert not rejected(session, sql, {**a, "r": 10})
    assert rejected(session, sql, {**a, "r": 11})


def test_status_and_financial_constraints(session, base_rows):
    assert rejected(session, "UPDATE orders SET status='nonsense' WHERE id=:o", {"o": base_rows["order"]})
    ok = "INSERT INTO financial_entries(type,amount,entry_date) VALUES (:t,:a,'2026-01-01')"
    assert not rejected(session, ok, {"t": "income", "a": 1000})
    assert rejected(session, ok, {"t": "income", "a": 0})
    assert rejected(session, ok, {"t": "loan", "a": 5})
    assert rejected(session, "INSERT INTO accounting_periods(start_date,end_date) VALUES ('2026-02-01','2026-01-01')")


def test_cost_params_shape_and_uniqueness(session):
    step = session.execute(text("INSERT INTO production_steps(code,name,seq) VALUES ('cp','cp',98) RETURNING id")).scalar()
    labor = "INSERT INTO cost_params(kind,step_id,amount) VALUES ('labor_rate',:s,:a)"
    assert not rejected(session, labor, {"s": step, "a": 200000})
    assert rejected(session, labor, {"s": step, "a": 300000})  # دستمزد تکراری برای یک مرحله
    assert rejected(session, "INSERT INTO cost_params(kind,percent) VALUES ('labor_rate',10)")
    assert not rejected(session, "INSERT INTO cost_params(kind,percent) VALUES ('overhead_percent',10)")
    assert rejected(session, "INSERT INTO cost_params(kind,percent) VALUES ('overhead_percent',12)")


def test_audit_log_is_append_only(session):
    session.execute(text("INSERT INTO audit_log(action,entity,result) VALUES ('create','order','ok')"))
    assert session.execute(text("SELECT count(*) FROM audit_log")).scalar() == 1
    assert rejected(session, "UPDATE audit_log SET result='changed'")
    assert rejected(session, "DELETE FROM audit_log")
    assert rejected(session, "TRUNCATE audit_log")
    assert session.execute(text("SELECT result FROM audit_log")).scalar() == "ok"
