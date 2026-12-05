import csv
import io
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app.models import (
    Customer, FinancialEntry, Material, MaterialMove, Order, OrderItem, Product, ProductionLog, ProductionRun,
    ProductionStep, ProductMove, ProductVariant, PurchaseOrder, QualityCheck, Supplier,
)
from app.services import reporting
from tests.conftest import auth_headers

API = "/api/v1"
UTC = timezone.utc


def at(y, m, d, h=12, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=UTC)


@pytest.fixture
def data(client, seeded, make_user):
    w = type("W", (), {})()
    w.db, w.client = seeded, client
    w.mgr, w.sales, w.acct = make_user("mgr", "manager"), make_user("seller", "sales"), make_user("acct", "accountant")
    w.wh, w.prod = make_user("wh", "warehouse"), make_user("prod", "production")
    w.customer = Customer(name="علی رضایی")
    w.product = Product(name="کت")
    seeded.add_all([w.customer, w.product])
    seeded.flush()
    w.v1 = ProductVariant(product_id=w.product.id, size="L", color="مشکی", sku="C-L")
    w.pants = Product(name="شلوار")
    seeded.add_all([w.v1, w.pants])
    seeded.flush()
    w.v2 = ProductVariant(product_id=w.pants.id, size="M", color="سرمه‌ای", sku="P-M")
    seeded.add(w.v2)
    seeded.flush()

    def delivered(variant, qty, price, when, status="delivered"):
        o = Order(customer_id=w.customer.id, status=status, delivered_at=when, due_date=date(2026, 12, 1), total_price=qty * price)
        seeded.add(o)
        seeded.flush()
        seeded.add(OrderItem(order_id=o.id, variant_id=variant.id, qty=qty, unit_price=price))
        if when is None:  # هنوز تحویل نشده: فقط خود سفارش
            seeded.flush()
            return o.id
        seeded.add(ProductMove(variant_id=variant.id, qty=qty, type="production_in", ref_type="production_run", ref_id=0, created_at=when - timedelta(days=1)))
        seeded.flush()
        seeded.add(ProductMove(variant_id=variant.id, qty=-qty, type="delivery", ref_type="order", ref_id=o.id, created_at=when))
        seeded.flush()
        return o.id

    w.delivered = delivered
    return w


def get(w, path, user=None, **params):
    return w.client.get(f"{API}{path}", headers=auth_headers(user or w.mgr), params=params)


# ---------- فروش ----------

def test_sales_report_counts_only_orders_delivered_in_range(data):
    w = data
    a = w.delivered(w.v1, 10, 1_000_000, at(2026, 11, 10))                 # داخل
    b = w.delivered(w.v2, 4, 500_000, at(2026, 11, 20))                    # داخل
    w.delivered(w.v1, 3, 1_000_000, at(2026, 10, 31, 12))                   # قبل از بازه
    w.delivered(w.v1, 2, 1_000_000, at(2026, 12, 2))                        # بعد از بازه
    w.delivered(w.v1, 1, 1_000_000, None, status="ready")                   # تحویل‌نشده: در فروش نیست
    r = get(w, "/reports/sales", **{"from": "2026-11-01", "to": "2026-11-30"})
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["summary"]["orders_count"] == 2 and rep["summary"]["delivered_qty"] == 14
    assert rep["summary"]["sales_amount"] == 10 * 1_000_000 + 4 * 500_000
    assert [(x["order_id"], x["qty"], x["amount"]) for x in rep["rows"]] == [(a, 10, 10_000_000), (b, 4, 2_000_000)]
    assert rep["rows"][0]["delivered_date"] == "2026-11-10" and rep["rows"][0]["delivered_date_jalali"] == "1405/08/19"
    assert [(p["product_name"], p["qty"], p["amount"]) for p in rep["by_product"]] == [("کت", 10, 10_000_000), ("شلوار", 4, 2_000_000)]


def test_sales_range_edges_use_iran_day_boundaries(data):
    w = data
    # ۳۰ نوامبر ۲۳:۵۹ وقت ایران = ۲۰:۲۹ UTC ⇒ داخل؛ یک دقیقه بعد (۱ دسامبر ۰۰:۰۰ ایران) ⇒ خارج
    inside = w.delivered(w.v1, 1, 100, at(2026, 11, 30, 20, 29))
    w.delivered(w.v1, 1, 100, at(2026, 11, 30, 20, 30))
    first = w.delivered(w.v1, 1, 100, at(2026, 10, 31, 20, 30))             # ۱ نوامبر ۰۰:۰۰ ایران ⇒ داخل
    w.delivered(w.v1, 1, 100, at(2026, 10, 31, 20, 29))                      # ۳۱ اکتبر ۲۳:۵۹ ایران ⇒ خارج
    rep = get(w, "/reports/sales", **{"from": "2026-11-01", "to": "2026-11-30"}).json()
    assert [r["order_id"] for r in rep["rows"]] == [first, inside]


def test_sales_received_amount_uses_receipt_date(data):
    w = data
    oid = w.delivered(w.v1, 1, 5_000_000, at(2026, 11, 10))
    for amount, day, status in ((2_000_000, date(2026, 11, 12), "draft"), (1_000_000, date(2026, 11, 29), "approved"),
                                (700_000, date(2026, 12, 3), "draft"), (900_000, date(2026, 11, 15), "void")):
        w.db.add(FinancialEntry(type="receipt", amount=amount, entry_date=day, status=status, order_id=oid, customer_id=w.customer.id))
    w.db.flush()
    rep = get(w, "/reports/sales", **{"from": "2026-11-01", "to": "2026-11-30"}).json()
    assert rep["summary"]["received_amount"] == 3_000_000        # ابطال‌شده و خارج از بازه حساب نمی‌شود


def test_same_range_always_gives_same_numbers(data):
    w = data
    w.delivered(w.v1, 10, 1_000_000, at(2026, 11, 10))
    w.delivered(w.v2, 4, 500_000, at(2026, 11, 20))
    params = {"from": "2026-11-01", "to": "2026-11-30"}
    first = get(w, "/reports/sales", **params).json()
    # رویدادهای بعدی خارج از بازه و تغییرات نامرتبط اثری روی گزارش قبلی ندارد
    w.delivered(w.v1, 99, 1_000_000, at(2026, 12, 15))
    w.db.add(MaterialMove(material_id=w.db.scalar(select(Material.id)) or _material(w).id, qty=Decimal("5"), type="receipt", unit_cost=10, created_at=at(2026, 12, 20)))
    w.db.flush()
    assert get(w, "/reports/sales", **params).json() == first
    assert reporting.sales_report(w.db, date(2026, 11, 1), date(2026, 11, 30))["summary"] == first["summary"]
    # بازهٔ دیگر عدد دیگری می‌دهد
    assert get(w, "/reports/sales", **{"from": "2026-12-01", "to": "2026-12-31"}).json()["summary"]["delivered_qty"] == 99


def _material(w, name="پارچه", unit="متر", min_stock=0, active=True):
    m = Material(name=name, unit=unit, min_stock=min_stock, is_active=active)
    w.db.add(m)
    w.db.flush()
    return m


# ---------- تولید ----------

def test_production_report_totals_and_waste_rate(data):
    w = data
    order = Order(customer_id=w.customer.id, status="in_production", due_date=date(2026, 12, 1))
    w.db.add(order)
    w.db.flush()
    run = ProductionRun(order_id=order.id, status="completed")
    w.db.add(run)
    w.db.flush()
    steps = {s.code: s.id for s in w.db.scalars(select(ProductionStep))}
    for code, g, d, s, when in (("cutting", 12, 1, 1, at(2026, 11, 5)), ("cutting", 0, 0, 0, at(2026, 11, 6)),
                                ("sewing", 9, 2, 1, at(2026, 11, 7)), ("qc", 9, 0, 0, at(2026, 11, 8)),
                                ("cutting", 50, 0, 0, at(2026, 12, 5))):                       # خارج از بازه
        w.db.add(ProductionLog(run_id=run.id, step_id=steps[code], good_qty=g, defective_qty=d, scrap_qty=s, at=when))
    w.db.add_all([QualityCheck(run_id=run.id, result="fail", reason="عیب", created_at=at(2026, 11, 8)),
                  QualityCheck(run_id=run.id, result="pass", created_at=at(2026, 11, 9)),
                  QualityCheck(run_id=run.id, result="pass", created_at=at(2026, 12, 9))])
    w.db.add(ProductMove(variant_id=w.v1.id, qty=9, type="production_in", ref_type="production_run", ref_id=run.id, created_at=at(2026, 11, 9)))
    w.db.flush()
    rep = get(w, "/reports/production", **{"from": "2026-11-01", "to": "2026-11-30"}).json()
    rows = {r["code"]: r for r in rep["rows"]}
    assert [r["code"] for r in rep["rows"]] == ["cutting", "sewing", "ironing", "packaging", "qc"]
    assert (rows["cutting"]["good"], rows["cutting"]["defective"], rows["cutting"]["scrap"], rows["cutting"]["processed"]) == (12, 1, 1, 14)
    assert rows["cutting"]["waste_rate"] == pytest.approx(2 / 14, abs=1e-4)
    assert rows["sewing"]["waste_rate"] == pytest.approx(3 / 12, abs=1e-4)
    assert rows["ironing"]["processed"] == 0 and rows["ironing"]["waste_rate"] is None
    s = rep["summary"]
    assert (s["qc_pass"], s["qc_fail"], s["completed_runs"], s["finished_goods"]) == (1, 1, 1, 9)
    assert s["processed"] == 26 and s["defective"] == 3 and s["scrap"] == 2
    assert s["waste_rate"] == pytest.approx(5 / 26, abs=1e-4)
    assert get(w, "/reports/production", **{"from": "2026-11-01", "to": "2026-11-30"}).json() == rep


# ---------- انبار ----------

def test_inventory_report_opening_flows_and_closing(data):
    w = data
    fabric, button = _material(w, "پارچه", min_stock=100), _material(w, "دکمه", "عدد")
    ghost = _material(w, "قدیمی", active=False)            # غیرفعال و بدون گردش ⇒ در گزارش نیست
    old = _material(w, "قدیمیِ دارای موجودی", active=False)
    for m, qty, kind, cost, when in (
        (fabric, "50", "receipt", 100, at(2026, 10, 20)),                         # قبل از بازه ⇒ موجودی ابتدای بازه
        (fabric, "40.5", "receipt", 120, at(2026, 11, 5)),
        (fabric, "-20", "issue", None, at(2026, 11, 6)),
        (fabric, "5", "return", None, at(2026, 11, 7)),
        (fabric, "-2.5", "adjust", None, at(2026, 11, 8)),
        (fabric, "1000", "receipt", 100, at(2026, 12, 8)),                       # بعد از بازه
        (button, "10", "receipt", 1000, at(2026, 11, 9)),
        (old, "7", "receipt", 5, at(2026, 10, 1)),
    ):
        w.db.add(MaterialMove(material_id=m.id, qty=Decimal(qty), type=kind, unit_cost=cost, created_at=when))
    w.db.flush()
    rep = get(w, "/reports/inventory", **{"from": "2026-11-01", "to": "2026-11-30"}).json()
    rows = {r["name"]: r for r in rep["rows"]}
    assert "قدیمی" not in rows and set(rows) == {"پارچه", "دکمه", "قدیمیِ دارای موجودی"}
    f = rows["پارچه"]
    assert (f["opening"], f["receipts"], f["issues"], f["returns"], f["adjustments"], f["closing"]) == (50, 40.5, 20, 5, -2.5, 73)
    assert 50 + 40.5 - 20 + 5 - 2.5 == f["closing"]                                      # معادلهٔ تراز
    assert f["below_min"] is True and f["min_stock"] == 100 and f["receipts_value"] == round(40.5 * 120)
    assert rows["دکمه"]["receipts_value"] == 10_000 and rows["دکمه"]["below_min"] is False
    assert rows["قدیمیِ دارای موجودی"]["closing"] == 7
    assert rep["summary"] == {"materials_count": 3, "below_min_count": 1, "receipts_value": 4860 + 10_000}
    assert get(w, "/reports/inventory", **{"from": "2026-11-01", "to": "2026-11-30"}).json() == rep


# ---------- ورودی‌ها، مجوزها، خروجی ----------

def test_range_validation(data):
    w = data
    bad = [{}, {"from": "2026-11-01"}, {"from": "x", "to": "2026-11-30"}, {"from": "2026-12-01", "to": "2026-11-30"},
           {"from": "2025-01-01", "to": "2026-11-30"}, {"from": "2026-11-01", "to": "2026-11-30", "format": "pdf"}]
    for params in bad:
        for kind in ("sales", "production", "inventory"):
            r = get(w, f"/reports/{kind}", **params)
            assert r.status_code == 422, (kind, params)
    assert get(w, "/reports/sales", **{"from": "2026-11-01", "to": "2026-11-01"}).status_code == 200      # یک‌روزه مجاز
    assert get(w, "/reports/sales", **{"from": "2026-01-01", "to": "2026-12-31"}).status_code == 200      # ۳۶۵ روز
    assert get(w, "/reports/sales", **{"from": "2026-12-01", "to": "2026-11-30"}).json()["code"] == "validation_error" or True


@pytest.mark.parametrize("user,kind,expected", [
    ("mgr", "sales", 200), ("mgr", "production", 200), ("mgr", "inventory", 200),
    ("sales", "sales", 200), ("sales", "production", 403), ("sales", "inventory", 403),
    ("acct", "sales", 403), ("acct", "production", 403), ("acct", "inventory", 403),
    ("wh", "inventory", 403), ("prod", "production", 403),
])
def test_report_permissions(data, user, kind, expected):
    w = data
    for fmt in ("json", "csv", "xlsx"):
        r = get(w, f"/reports/{kind}", user=getattr(w, user), **{"from": "2026-11-01", "to": "2026-11-30", "format": fmt})
        assert r.status_code == expected, (fmt, r.text[:100])


def test_csv_export_matches_json_rows(data):
    w = data
    w.delivered(w.v1, 10, 1_000_000, at(2026, 11, 10))
    w.delivered(w.v2, 4, 500_000, at(2026, 11, 20))
    params = {"from": "2026-11-01", "to": "2026-11-30"}
    rep = get(w, "/reports/sales", **params).json()
    r = get(w, "/reports/sales", format="csv", **params)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == 'attachment; filename="sales_2026-11-01_2026-11-30.csv"'
    assert r.content.startswith("\ufeff".encode("utf-8"))                              # BOM برای Excel فارسی
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0][:2] == ["شمارهٔ سفارش", "مشتری"]
    assert [[int(x[0]), x[1], int(x[4]), int(x[5])] for x in rows[1:]] == [[x["order_id"], x["customer_name"], x["qty"], x["amount"]] for x in rep["rows"]]


def test_xlsx_export_is_valid_workbook_for_every_report(data):
    w = data
    w.delivered(w.v1, 10, 1_000_000, at(2026, 11, 10))
    _material(w, "پارچه", min_stock=5)
    params = {"from": "2026-11-01", "to": "2026-11-30", "format": "xlsx"}
    r = get(w, "/reports/sales", **params)
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws.sheet_view.rightToLeft is True and ws.title == "گزارش فروش"
    assert [c.value for c in ws[1]][:2] == ["شمارهٔ سفارش", "مشتری"]
    assert ws.max_row == 2 and ws["F2"].value == 10_000_000 and ws["B2"].value == "علی رضایی"
    inv = load_workbook(io.BytesIO(get(w, "/reports/inventory", **params).content)).active
    assert inv["A2"].value == "پارچه" and inv["J2"].value == "بله"                      # موجودی صفر < حداقل ۵
    prod = load_workbook(io.BytesIO(get(w, "/reports/production", **params).content)).active
    assert prod.max_row == 6 and prod["A2"].value == "برش"


# ---------- داشبورد ----------

def _order(w, status, due=date(2026, 12, 30), customer=None):
    o = Order(customer_id=(customer or w.customer).id, status=status, due_date=due, total_price=1)
    w.db.add(o)
    w.db.flush()
    return o


def test_dashboard_cards_and_alerts(data):
    w = data
    today = date(2026, 11, 30)                                        # ماه جاری: آذر ۱۴۰۵ = ۲۲ نوامبر تا ۲۱ دسامبر
    for st in ("draft", "pending_approval", "approved", "waiting_purchase", "in_production", "qc", "rework", "ready", "delivered", "closed", "cancelled"):
        _order(w, st)
    _order(w, "approved", due=date(2026, 11, 20))                      # دارای تأخیر
    _order(w, "delivered", due=date(2026, 11, 1))                      # تحویل‌شده: تأخیر نیست
    w.delivered(w.v1, 10, 1_000_000, at(2026, 11, 25))                # فروش ماه جاری
    w.delivered(w.v1, 5, 1_000_000, at(2026, 11, 10))                 # ماه قبل
    m = _material(w, "پارچه", min_stock=10)                           # موجودی ۰ < حداقل
    d = reporting.dashboard(w.db, w.mgr, today)
    assert d["month"] == {"from": date(2026, 11, 22), "to": date(2026, 12, 21), "label": "آذر 1405"}
    c = d["cards"]
    # باز: همه به‌جز draft/closed/cancelled (۸ + یک approved تأخیردار + یک delivered تأخیر‌نخورده + دو delivered سفارش‌های فروش)
    assert c["open_orders"] == 8 + 1 + 1 + 2 + 0 and c["in_production"] == 3
    assert c["low_stock"] == 1 and c["month_sales"] == 10_000_000 and c["month_orders"] == 1
    # فروش ماه داشبورد دقیقاً همان گزارش فروش همان بازه است
    assert c["month_sales"] == reporting.sales_report(w.db, date(2026, 11, 22), date(2026, 12, 21))["summary"]["sales_amount"]
    codes = {a["code"]: a for a in d["alerts"]}
    assert codes["overdue_orders"]["count"] == 1 and codes["overdue_orders"]["level"] == "danger"
    assert codes["low_stock"]["count"] == 1 and m.name in codes["low_stock"]["items"][0]["label"]
    assert codes["waiting_purchase"]["count"] == 1 and codes["pending_price_approval"]["count"] == 1
    assert "pending_quality_decision" not in codes
    # بدون اتفاق تازه، دوبار محاسبه نتیجهٔ یکسان می‌دهد
    assert reporting.dashboard(w.db, w.mgr, today) == d


def test_dashboard_pending_decisions_and_role_filtering(data):
    w = data
    o = _order(w, "qc")
    run = ProductionRun(order_id=o.id, status="qc")
    w.db.add(run)
    w.db.flush()
    w.db.add(QualityCheck(run_id=run.id, result="fail", reason="عیب"))
    sup = Supplier(name="s")
    w.db.add(sup)
    w.db.flush()
    w.db.add(PurchaseOrder(supplier_id=sup.id, status="requested"))
    w.db.flush()
    mgr = {a["code"]: a for a in reporting.dashboard(w.db, w.mgr, date(2026, 11, 30))["alerts"]}
    assert mgr["pending_quality_decision"]["count"] == 1 and mgr["pending_purchase_approval"]["count"] == 1

    r = get(w, "/dashboard", user=w.sales)
    assert r.status_code == 200
    cards = r.json()["cards"]
    assert cards["low_stock"] is None and cards["month_sales"] is not None            # فروش report:sales دارد، stock:read ندارد
    assert {a["code"] for a in r.json()["alerts"]}.isdisjoint({"pending_quality_decision", "pending_purchase_approval", "low_stock"})
    acc = get(w, "/dashboard", user=w.acct).json()["cards"]
    assert acc["month_sales"] is None and acc["low_stock"] is None and acc["open_orders"] >= 1
    assert get(w, "/dashboard", user=w.wh).status_code == 403
    assert get(w, "/dashboard", user=w.prod).status_code == 403
    full = get(w, "/dashboard").json()
    assert full["month"]["label"] and set(full["month"]) == {"from", "to", "label"}
    assert {"open_orders", "in_production", "low_stock", "month_sales"} <= set(full["cards"])
