from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import (
    CostParam, Customer, Material, MaterialMove, Order, OrderCost, Product, ProductMove, ProductionLog, ProductionRun,
    ProductionStep, ProductVariant,
)
from app.services import costing
from tests.conftest import auth_headers
from tests.test_delivery import deliver, ready_order
from tests.test_production import shop  # noqa: F401
from tests.test_stock import actions, world  # noqa: F401

API = "/api/v1"
RATES = {"cutting": 5_000, "sewing": 20_000, "ironing": 3_000, "packaging": 2_000, "qc": 1_000}


def set_rates(db, rates=RATES, overhead_percent=Decimal("10"), base="labor"):
    steps = {s.code: s for s in db.scalars(select(ProductionStep))}
    for code, amount in rates.items():
        db.add(CostParam(kind="labor_rate", step_id=steps[code].id, amount=amount))
    if overhead_percent is not None:
        db.add(CostParam(kind="overhead_percent", percent=overhead_percent, base=base))
    db.flush()


@pytest.fixture
def example(seeded):
    """مثال عددیِ دستی (همان محاسبهٔ روی کاغذ):

    پارچه: رسید ۱: ۱۰ متر × ۱۰۰٬۰۰۰ ← حواله ۵ متر (میانگین ۱۰۰٬۰۰۰ ⇒ ۵۰۰٬۰۰۰)
           رسید ۲: ۱۰ متر × ۱۲۰٬۰۰۰ ← حواله ۸ متر (میانگین (۱٬۰۰۰٬۰۰۰+۱٬۲۰۰٬۰۰۰)÷۲۰=۱۱۰٬۰۰۰ ⇒ ۸۸۰٬۰۰۰)
           جمع ۱٬۳۸۰٬۰۰۰ برای ۱۳ متر
    دکمه: رسید ۱۰۰ × ۱٬۰۰۰ ← حواله ۸۴ ⇒ ۸۴٬۰۰۰          مواد = ۱٬۴۶۴٬۰۰۰
    دستمزد (قطعهٔ پردازش‌شده × نرخ): برش ۱۴×۵٬۰۰۰ + دوخت ۱۲×۲۰٬۰۰۰ + اتو ۱۲×۳٬۰۰۰ + بسته‌بندی ۱۲×۲٬۰۰۰ + کنترل ۱۲×۱٬۰۰۰
           = ۷۰٬۰۰۰ + ۲۴۰٬۰۰۰ + ۳۶٬۰۰۰ + ۲۴٬۰۰۰ + ۱۲٬۰۰۰ = ۳۸۲٬۰۰۰
    سربار ۱۰٪ دستمزد = ۳۸٬۲۰۰ ؛ جمع = ۱٬۸۸۴٬۲۰۰ ؛ تحویل ۱۲ قطعه ⇒ بهای هر واحد = ۱۵۷٬۰۱۶٫۶۷ ≈ ۱۵۷٬۰۱۷
    """
    db = seeded
    customer, product = Customer(name="مشتری"), Product(name="کت")
    fabric, button = Material(name="پارچه", unit="متر", min_stock=0), Material(name="دکمه", unit="عدد", min_stock=0)
    db.add_all([customer, product, fabric, button])
    db.flush()
    variant = ProductVariant(product_id=product.id, size="L", color="مشکی", sku="EX-1")
    order = Order(customer_id=customer.id, status="delivered", due_date=datetime.now(timezone.utc).date() + timedelta(days=5), delivered_at=datetime.now(timezone.utc))
    db.add_all([variant, order])
    db.flush()

    def move(material, qty, type_, cost=None, ref=True):
        m = MaterialMove(material_id=material.id, qty=Decimal(qty), type=type_, unit_cost=cost, ref_type="order" if ref else None, ref_id=order.id if ref else None)
        db.add(m)
        db.flush()
        return m

    move(fabric, 10, "receipt", 100_000, ref=False)
    move(fabric, -5, "issue")
    move(fabric, 10, "receipt", 120_000, ref=False)
    move(fabric, -8, "issue")
    move(button, 100, "receipt", 1_000, ref=False)
    move(button, -84, "issue")

    run = ProductionRun(order_id=order.id, status="completed")
    db.add(run)
    db.flush()
    steps = {s.code: s for s in db.scalars(select(ProductionStep))}
    for code, (good, defective) in {"cutting": (12, 2), "sewing": (12, 0), "ironing": (12, 0), "packaging": (12, 0), "qc": (12, 0)}.items():
        db.add(ProductionLog(run_id=run.id, step_id=steps[code].id, good_qty=good, defective_qty=defective, scrap_qty=0))
    db.add(ProductMove(variant_id=variant.id, qty=12, type="production_in", ref_type="production_run", ref_id=run.id))
    db.flush()
    db.add(ProductMove(variant_id=variant.id, qty=-12, type="delivery", ref_type="order", ref_id=order.id))
    db.flush()
    set_rates(db)
    return type("Ex", (), {"db": db, "order": order, "fabric": fabric, "button": button, "move": staticmethod(move)})


# ---------- تست واحد با مثال عددی دستی ----------

def test_manual_numeric_example(example):
    r = costing.compute(example.db, example.order.id)
    fab = next(m for m in r["materials"] if m["name"] == "پارچه")
    assert (fab["qty"], fab["amount"], fab["avg_cost"]) == (13.0, 1_380_000, 106_154)       # ۱٬۳۸۰٬۰۰۰ ÷ ۱۳
    assert next(m for m in r["materials"] if m["name"] == "دکمه")["amount"] == 84_000
    assert r["materials_cost"] == 1_464_000
    assert {l["step_code"]: l["amount"] for l in r["labor"]} == {"cutting": 70_000, "sewing": 240_000, "ironing": 36_000, "packaging": 24_000, "qc": 12_000}
    assert r["labor_cost"] == 382_000
    assert r["overhead"] == {"percent": 10.0, "base": "labor", "amount": 38_200}
    assert (r["total_cost"], r["qty"], r["unit_cost"]) == (1_884_200, 12, 157_017)
    assert r["warnings"] == [] and r["provisional"] is False and r["frozen"] is False


def test_overhead_can_be_a_percent_of_materials(example):
    db = example.db
    oh = db.scalar(select(CostParam).where(CostParam.kind == "overhead_percent"))
    oh.base = "materials"
    db.flush()
    r = costing.compute(db, example.order.id)
    assert r["overhead"]["amount"] == 146_400                                              # ۱۰٪ از ۱٬۴۶۴٬۰۰۰
    assert (r["total_cost"], r["unit_cost"]) == (1_992_400, 166_033)                       # ÷۱۲ = ۱۶۶٬۰۳۳٫۳۳


def test_weighted_average_ignores_later_receipts_and_returns_reduce_cost(example):
    db = example.db
    base = costing.compute(db, example.order.id)["total_cost"]
    example.move(example.fabric, 100, "receipt", 999_000, ref=False)                      # رسید گران‌تر بعد از حواله‌ها
    assert costing.compute(db, example.order.id)["total_cost"] == base                    # ارزش حواله‌های قبلی عوض نمی‌شود
    example.move(example.fabric, 2, "return")                                              # برگشت ۲ متر (میانگین آن لحظه: ۱۰۰ متر گران هم در رسیدهاست)
    r = costing.compute(db, example.order.id)
    fab = next(m for m in r["materials"] if m["name"] == "پارچه")
    assert fab["qty"] == 11.0                                                              # ۱۳ − ۲
    avg_at_return = Decimal(10 * 100_000 + 10 * 120_000 + 100 * 999_000) / 120
    assert fab["amount"] == round(Decimal(1_380_000) - 2 * avg_at_return)


def test_missing_prices_and_rates_are_reported_not_hidden(example):
    db = example.db
    db.query(CostParam).delete()
    db.flush()
    r = costing.compute(db, example.order.id)
    codes = {w["code"] for w in r["warnings"]}
    assert codes == {"missing_labor_rate", "missing_overhead"}
    assert r["labor_cost"] == 0 and r["overhead_cost"] == 0 and r["total_cost"] == 1_464_000
    # حوالهٔ بدون رسید قیمت‌دار
    ghost = Material(name="بی‌قیمت", unit="متر", min_stock=0)
    db.add(ghost)
    db.flush()
    example.move(ghost, 5, "adjust", ref=False)
    example.move(ghost, -2, "issue")
    r = costing.compute(db, example.order.id)
    assert "missing_material_price" in {w["code"] for w in r["warnings"]}
    assert next(m for m in r["materials"] if m["name"] == "بی‌قیمت")["amount"] == 0


def test_no_delivery_gives_provisional_quantity(example):
    db = example.db
    other = Order(customer_id=example.order.customer_id, status="ready", due_date=example.order.due_date)
    db.add(other)
    db.flush()
    r = costing.compute(db, other.id)
    assert r["provisional"] is True and r["qty"] == 0 and r["unit_cost"] is None and r["total_cost"] == 0


# ---------- پارامترها: ویرایش فقط مدیر، با ممیزی ----------

def test_params_editing_permissions_and_audit(shop, make_user):  # noqa: F811
    w = shop
    acct = make_user("cost_acct", "accountant")
    get = lambda u: w.client.get(f"{API}/costing/params", headers=auth_headers(u))  # noqa: E731
    put = lambda u, body: w.client.put(f"{API}/costing/params", headers=auth_headers(u), json=body)  # noqa: E731
    empty = get(acct).json()
    assert [r["step_code"] for r in empty["labor_rates"]] == ["cutting", "sewing", "ironing", "qc", "packaging"]
    assert all(r["amount"] is None for r in empty["labor_rates"]) and empty["overhead"] is None
    assert get(w.sales).status_code == 403 and get(w.wh).status_code == 403

    body = {"labor_rates": [{"step_code": "cutting", "amount": 5_000}, {"step_code": "sewing", "amount": 20_000}], "overhead": {"percent": 12.5, "base": "labor"}}
    for user in (acct, w.sales, w.wh, w.prod):
        assert put(user, body).status_code == 403
    assert get(acct).json()["overhead"] is None                                             # رد شده ⇒ بدون اثر
    r = put(w.mgr, body)
    assert r.status_code == 200
    out = r.json()
    assert {x["step_code"]: x["amount"] for x in out["labor_rates"]}["sewing"] == 20_000 and out["overhead"] == {"percent": 12.5, "base": "labor"}
    row = actions(w.db, "cost_param", "costing.params.update")[0]
    assert row.user_id == w.mgr.id and row.before["labor_rates"]["cutting"] is None and row.after["labor_rates"]["cutting"] == 5_000
    assert row.before["overhead"] is None and row.after["overhead"] == {"percent": "12.50", "base": "labor"}

    # ویرایشِ بخشی: بقیه دست‌نخورده؛ بدون تغییر ⇒ بدون ممیزی
    assert put(w.mgr, {"labor_rates": [{"step_code": "cutting", "amount": 5_000}]}).status_code == 200
    assert len(actions(w.db, "cost_param", "costing.params.update")) == 1
    put(w.mgr, {"labor_rates": [{"step_code": "cutting", "amount": 6_000}]})
    row = actions(w.db, "cost_param", "costing.params.update")[1]
    assert row.before["labor_rates"]["cutting"] == 5_000 and row.after["labor_rates"]["cutting"] == 6_000 and row.after["labor_rates"]["sewing"] == 20_000
    for bad in ({}, {"labor_rates": []}, {"labor_rates": [{"step_code": "cutting", "amount": -1}]}, {"labor_rates": [{"step_code": "nope", "amount": 1}]},
                {"labor_rates": [{"step_code": "cutting", "amount": 1}, {"step_code": "cutting", "amount": 2}]},
                {"overhead": {"percent": 501, "base": "labor"}}, {"overhead": {"percent": -1, "base": "labor"}}, {"overhead": {"percent": 5, "base": "profit"}}, {"bogus": 1}):
        assert put(w.mgr, bad).status_code == 422, bad
    assert len(actions(w.db, "cost_param", "costing.params.update")) == 2
    assert w.db.scalar(select(CostParam.amount).where(CostParam.kind == "labor_rate", CostParam.amount == 6_000)) == 6_000


# ---------- گزارش بهای هر سفارش: ثابت‌سازی هنگام تحویل ----------

def test_cost_report_is_frozen_at_delivery_and_refresh_is_audited(shop, make_user):  # noqa: F811
    w = shop
    acct = make_user("cost_acct2", "accountant")
    oid = ready_order(w)
    rates = {"labor_rates": [{"step_code": c, "amount": a} for c, a in {"cutting": 1_000, "sewing": 2_000, "ironing": 3_000, "packaging": 4_000, "qc": 500}.items()],
             "overhead": {"percent": 10, "base": "labor"}}
    assert w.client.put(f"{API}/costing/params", headers=auth_headers(w.mgr), json=rates).status_code == 200
    cost = lambda u=acct: w.client.get(f"{API}/orders/{oid}/cost", headers=auth_headers(u)).json()  # noqa: E731

    pre = cost()                                                                              # پیش از تحویل: زنده و موقت
    assert pre["frozen"] is False and pre["provisional"] is True and pre["qty"] == 14
    assert w.db.scalars(select(OrderCost)).all() == []

    assert deliver(w, oid, received=0).status_code == 200
    frozen = cost()
    # مواد: ۲۲٫۰۵ + ۳۰٫۸ متر و ۸۴ دکمه، همه ۱۰۰٬۰۰۰ ؛ دستمزد: ۱۴×(۱۰۰۰+۲۰۰۰+۳۰۰۰+۴۰۰۰+۵۰۰)
    assert frozen["frozen"] is True and frozen["provisional"] is False and frozen["frozen_at"]
    assert frozen["materials_cost"] == 2_205_000 + 3_080_000 + 8_400_000 == 13_685_000
    assert frozen["labor_cost"] == 147_000 and frozen["overhead_cost"] == 14_700
    assert (frozen["total_cost"], frozen["qty"], frozen["unit_cost"]) == (13_846_700, 14, 989_050)
    assert frozen["warnings"] == []
    assert actions(w.db, "order_cost", "costing.freeze")[0].user_id == w.mgr.id

    # با عوض‌شدن نرخ‌ها، گزارش سفارش تحویل‌شده عوض نمی‌شود
    w.client.put(f"{API}/costing/params", headers=auth_headers(w.mgr), json={"labor_rates": [{"step_code": "sewing", "amount": 50_000}], "overhead": {"percent": 20, "base": "materials"}})
    assert cost() == frozen
    listing = w.client.get(f"{API}/costing/orders", headers=auth_headers(acct)).json()
    assert listing["total"] == 1 and listing["items"][0]["unit_cost"] == 989_050 and listing["items"][0]["customer_name"]

    # محاسبهٔ مجدد فقط مدیر؛ با قبل/بعد در ممیزی
    assert w.client.post(f"{API}/orders/{oid}/cost/refresh", headers=auth_headers(acct)).status_code == 403
    assert cost() == frozen
    r = w.client.post(f"{API}/orders/{oid}/cost/refresh", headers=auth_headers(w.mgr))
    assert r.status_code == 200 and r.json()["total_cost"] != frozen["total_cost"]
    assert r.json()["labor_cost"] == 14 * (1_000 + 50_000 + 3_000 + 4_000 + 500) and r.json()["overhead"]["base"] == "materials"
    row = actions(w.db, "order_cost", "costing.refresh")[0]
    assert row.before["total_cost"] == 13_846_700 and row.after["total_cost"] == r.json()["total_cost"]
    n = len(actions(w.db, "order_cost"))
    w.client.post(f"{API}/orders/{oid}/cost/refresh", headers=auth_headers(w.mgr))           # بدون تغییر ⇒ بدون ممیزی
    assert len(actions(w.db, "order_cost")) == n


def test_delivery_works_without_cost_params_and_reports_warnings(shop):  # noqa: F811
    w = shop
    oid = ready_order(w)
    assert deliver(w, oid).status_code == 200                                                # پارامتر نیست ⇒ تحویل بی‌خطا
    r = w.client.get(f"{API}/orders/{oid}/cost", headers=auth_headers(w.mgr)).json()
    assert r["frozen"] is True and r["labor_cost"] == 0 and r["materials_cost"] == 13_685_000
    assert {x["code"] for x in r["warnings"]} == {"missing_labor_rate", "missing_overhead"}
    assert r["unit_cost"] == round(13_685_000 / 14)


@pytest.mark.parametrize("role,method,url,expected", [
    ("sales", "GET", "/costing/orders", 403), ("warehouse", "GET", "/orders/1/cost", 403), ("production", "GET", "/costing/params", 403),
    ("accountant", "GET", "/costing/orders", 200), ("accountant", "GET", "/orders/999999/cost", 404), ("manager", "GET", "/orders/999999/cost", 404),
    ("accountant", "POST", "/orders/1/cost/refresh", 403), ("manager", "POST", "/orders/999999/cost/refresh", 404),
])
def test_costing_permissions(shop, make_user, role, method, url, expected):  # noqa: F811
    user = make_user("cu_" + role, role)
    assert shop.client.request(method, API + url, headers=auth_headers(user)).status_code == expected
