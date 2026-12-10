"""تست سراسری مرحلهٔ ۱ (از طریق API): از ثبت مشتری و سفارش تا تحویل و بستن.

جریان: مشتری و سفارش ← تأیید ← کسری مواد ← درخواست/سفارش خرید و دریافت (جزئی و کامل) ← حواله ←
مراحل تولید ← کنترل کیفیت (یک رد و دوباره‌کاری) ← تحویل، دریافت وجه و بستن؛ به‌علاوه یک سفارش دوم
(موجودی کافی، لغو پس از حواله) تا همهٔ ۱۳ وضعیت سفارش دیده شود.

معیارهای بخش ۱۶ spec که این تست مستقیم بررسی می‌کند:
  ۱) طی‌شدن سفارش از ثبت تا تحویل با همهٔ وضعیت‌ها        ۲) موجودی منفی نشود و هر تغییر موجودی حرکت داشته باشد
  ۳) کاربر بدون مجوز (فراخوانی مستقیم API) رد شود            ۴) هر عملیات تغییردهنده در audit_log (قبل/بعد) باشد
  ۵) گزارش یک بازه همیشه همان عدد را بدهد                    ۸) سامانه با AI_ENABLED=false کار کند
بهای تمام‌شده (۶) و AI (۷) هنوز ساخته نشده‌اند و `docker compose up` (۹) در این محیط قابل اجرا نیست.
"""
import csv
import io
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select

from app.core.config import settings
from app.core.timeutil import local_today
from app.models import AuditLog, FinancialEntry, MaterialMove, Order, ProductMove
from app.models.orders import ORDER_STATUSES
from tests.conftest import auth_headers
from tests.test_orders import future

API = "/api/v1"
STEPS = ["cutting", "sewing", "ironing", "packaging"]


class Flow:
    """فراخوان API که برای هر درخواستِ تغییردهنده، ثبت ممیزی را هم‌زمان بررسی می‌کند (معیار ۴)."""

    def __init__(self, client, db):
        self.client, self.db = client, db
        self.mutations: list[tuple[str, str, int]] = []

    def _max_audit(self) -> int:
        return self.db.scalar(select(func.coalesce(func.max(AuditLog.id), 0)))

    def new_audit(self, after_id: int) -> list[AuditLog]:
        return list(self.db.scalars(select(AuditLog).where(AuditLog.id > after_id).order_by(AuditLog.id)))

    def call(self, user, method: str, url: str, body=None, expect=(200, 201)):
        before_id = self._max_audit()
        r = self.client.request(method, API + url, headers=auth_headers(user), json=body)
        assert r.status_code in expect, f"{method} {url} → {r.status_code} {r.text}"
        if method != "GET":
            rows = self.new_audit(before_id)
            assert rows, f"{method} {url}: هیچ ردیف ممیزی ثبت نشد"
            for row in rows:
                assert row.user_id == user.id, (url, row.action)
                assert row.before is not None or row.after is not None, (url, row.action)
                if row.entity == "order" and row.action != "order.create":      # انتقال‌ها و ویرایش‌ها: قبل و بعد هر دو
                    assert row.before is not None and row.after is not None, (url, row.action)
            self.mutations.append((method, url, len(rows)))
        return r

    def ok(self, user, method, url, body=None):
        return self.call(user, method, url, body).json()

    def denied(self, user, method, url, body=None, code=403):
        """رد شدن عملیات: خطای مورد انتظار و هیچ تغییری (حتی ممیزی) ثبت نشود (معیار ۳)."""
        before_id = self._max_audit()
        r = self.client.request(method, API + url, headers=auth_headers(user), json=body)
        assert r.status_code == code, f"{method} {url} → {r.status_code} {r.text}"
        assert self.new_audit(before_id) == [], f"{method} {url}: عملیات ردشده اثر ممیزی داشت"
        return r.json()


@pytest.fixture
def flow(client, make_user, seeded):
    f = Flow(client, seeded)
    f.mgr = make_user("manager1", "manager")
    f.sales = make_user("sales1", "sales")
    f.wh = make_user("warehouse1", "warehouse")
    f.prod = make_user("production1", "production")
    f.qa = make_user("quality1", "quality")
    f.acct = make_user("accountant1", "accountant")
    return f


def assert_ledger_is_sound(db):
    """معیار ۲: موجودی هیچ ماده/نوعی در هیچ لحظه منفی نبوده، و هر حرکت ردی در ممیزی دارد."""
    for model, key in ((MaterialMove, "material_id"), (ProductMove, "variant_id")):
        balance = defaultdict(Decimal)
        moves = list(db.scalars(select(model).order_by(model.id)))
        for m in moves:
            balance[getattr(m, key)] += m.qty
            assert balance[getattr(m, key)] >= 0, f"موجودی منفی پس از حرکت {m.id}"
        entity = "material_move" if model is MaterialMove else "product_move"
        audited = set(db.scalars(select(AuditLog.entity_id).where(AuditLog.entity == entity)))
        assert {m.id for m in moves} <= audited, "حرکتی بدون ردِ ممیزی"


def order_statuses_seen(db) -> set[str]:
    seen = set()
    for row in db.scalars(select(AuditLog).where(AuditLog.entity == "order")):
        for side in (row.before, row.after):
            if side and side.get("status"):
                seen.add(side["status"])
    return seen


def test_full_stage1_flow(flow):
    f = flow
    db, mgr, sales, wh, prod, qa = f.db, f.mgr, f.sales, f.wh, f.prod, f.qa
    ok = f.ok

    # ---------- داده‌های پایه (مدیر) و ثبت مشتری (فروش) ----------
    fabric = ok(mgr, "POST", "/materials", {"name": "پارچه", "unit": "متر", "min_stock": 5})
    lining = ok(mgr, "POST", "/materials", {"name": "آستر", "unit": "متر", "min_stock": 0})
    button = ok(mgr, "POST", "/materials", {"name": "دکمه", "unit": "عدد", "min_stock": 0})
    coat = ok(mgr, "POST", "/products", {"name": "کت"})
    v_l = ok(mgr, "POST", f"/products/{coat['id']}/variants", {"size": "L", "color": "مشکی", "sku": "COAT-L-BLK"})
    v_m = ok(mgr, "POST", f"/products/{coat['id']}/variants", {"size": "M", "color": "مشکی", "sku": "COAT-M-BLK"})
    for m, qty, waste in ((fabric, 1.5, 5), (lining, 2, 10), (button, 6, 0)):
        ok(mgr, "POST", f"/products/{coat['id']}/bom", {"material_id": m["id"], "qty_per_unit": qty, "waste_percent": waste})
    supplier = ok(mgr, "POST", "/suppliers", {"name": "پارچه‌فروشی نور"})
    customer = ok(sales, "POST", "/customers", {"name": "علی رضایی", "phone": "09121234567"})

    # ---------- ثبت و تأیید سفارش ----------
    order = ok(sales, "POST", "/orders", {
        "customer_id": customer["id"], "due_date": future(15),
        "items": [{"variant_id": v_l["id"], "qty": 10, "unit_price": 1_000_000}, {"variant_id": v_m["id"], "qty": 4, "unit_price": 2_000_000}],
    })
    oid = order["id"]
    assert order["status"] == "draft" and order["total_price"] == 18_000_000
    f.denied(sales, "POST", f"/orders/{oid}/approve", code=403)                       # فروش تأیید قیمت ندارد
    f.denied(mgr, "POST", f"/orders/{oid}/approve", code=409)                         # پیش‌نویس هنوز ارسال نشده
    assert ok(sales, "POST", f"/orders/{oid}/submit")["status"] == "pending_approval"
    f.denied(sales, "POST", f"/orders/{oid}/cancel", {"reason": "اشتباه"}, code=403)  # لغو فقط مدیر
    assert ok(mgr, "POST", f"/orders/{oid}/approve")["status"] == "approved"

    # ---------- کسری مواد ----------
    ok(wh, "POST", "/stock/receipt", {"material_id": fabric["id"], "qty": 10, "unit_cost": 100_000})
    ok(wh, "POST", "/stock/receipt", {"material_id": lining["id"], "qty": 10, "unit_cost": 50_000})
    f.denied(wh, "POST", "/stock/adjust", {"material_id": fabric["id"], "qty": 5, "reason": "تست مجوز"}, code=403)
    f.denied(mgr, "POST", "/stock/adjust", {"material_id": fabric["id"], "qty": -10.001, "reason": "بیشتر از موجودی"}, code=409)   # منفی نمی‌شود
    f.denied(wh, "POST", f"/orders/{oid}/allocate", code=409)                          # قبل از بررسی مواد
    needs = ok(mgr, "POST", f"/orders/{oid}/material-needs")
    assert needs["status"] == "waiting_purchase" and needs["sufficient"] is False
    short = {l["material_name"]: l["shortfall"] for l in needs["lines"]}
    assert short["پارچه"] == pytest.approx(12.05) and short["آستر"] == pytest.approx(20.8) and short["دکمه"] == 84
    f.denied(wh, "POST", f"/orders/{oid}/allocate", code=409)                          # موجودی کافی نیست

    # ---------- خرید و دریافت (جزئی، بعد کامل) ----------
    f.denied(wh, "POST", "/purchase-requests", {"order_id": oid}, code=403)
    req = ok(mgr, "POST", "/purchase-requests", {"order_id": oid})
    prices = {fabric["id"]: 100_000, lining["id"]: 50_000, button["id"]: 1_000}
    po_body = {"request_id": req["id"], "supplier_id": supplier["id"],
               "items": [{"material_id": i["material_id"], "unit_price": prices[i["material_id"]]} for i in req["items"]]}
    f.denied(qa, "POST", "/purchase-orders", po_body, code=403)
    po = ok(mgr, "POST", "/purchase-orders", po_body)
    f.denied(wh, "POST", f"/purchase-orders/{po['id']}/receive", {"items": [{"item_id": po["items"][0]["id"], "qty": 1}]}, code=409)  # هنوز تأیید نشده
    f.denied(wh, "POST", f"/purchase-orders/{po['id']}/approve", code=403)             # تأیید خرید فقط مدیر
    po = ok(mgr, "POST", f"/purchase-orders/{po['id']}/approve")
    item = {i["material_name"]: i for i in po["items"]}
    r1 = ok(wh, "POST", f"/purchase-orders/{po['id']}/receive", {"items": [{"item_id": item["پارچه"]["id"], "qty": 5}]})
    assert r1["status"] == "partially_received"
    f.denied(wh, "POST", f"/purchase-orders/{po['id']}/receive", {"items": [{"item_id": item["پارچه"]["id"], "qty": 7.051}]}, code=409)  # بیش از سفارش
    r2 = ok(wh, "POST", f"/purchase-orders/{po['id']}/receive", {"items": [
        {"item_id": item["پارچه"]["id"], "qty": 7.05}, {"item_id": item["آستر"]["id"], "qty": 20.8}, {"item_id": item["دکمه"]["id"], "qty": 84}]})
    assert r2["status"] == "payable_recorded" and r2["received_amount"] == r2["total_amount"]
    payables = list(db.scalars(select(FinancialEntry).where(FinancialEntry.type == "expense", FinancialEntry.supplier_id == supplier["id"])))
    assert len(payables) == 2 and sum(p.amount for p in payables) == r2["total_amount"]      # بدهی هر دریافت

    # ---------- بررسی دوباره و حواله ----------
    again = ok(mgr, "POST", f"/orders/{oid}/material-needs")
    assert again["sufficient"] is True and again["has_reservation"] is True
    f.denied(sales, "POST", f"/orders/{oid}/allocate", code=403)
    assert ok(wh, "POST", f"/orders/{oid}/allocate")["status"] == "materials_allocated"
    f.denied(prod, "POST", "/runs", {"order_id": 999999}, code=404)

    # ---------- تولید ----------
    f.denied(sales, "POST", "/runs", {"order_id": oid}, code=403)
    f.denied(mgr, "POST", f"/orders/{oid}/deliver", code=409)                          # هنوز ready نیست
    run = ok(prod, "POST", "/runs", {"order_id": oid})
    rid = run["id"]
    assert f.db.get(Order, oid).status == "in_production"
    f.denied(mgr, "POST", f"/orders/{oid}/cancel", {"reason": "پس از شروع تولید"}, code=409)   # لغو فقط قبل از تولید
    f.denied(prod, "POST", f"/runs/{rid}/log", {"step_code": "sewing", "good": 1}, code=422)   # ورودی مرحله خالی است
    f.denied(prod, "POST", f"/runs/{rid}/log", {"step_code": "cutting", "good": 15}, code=422)  # بیش از ورودی
    log = lambda step, **kw: ok(prod, "POST", f"/runs/{rid}/log", {"step_code": step, **kw})    # noqa: E731
    log("cutting", good=12, defective=2)
    for step in STEPS[1:]:
        r = log(step, good=12)
    assert r["status"] == "qc" and f.db.get(Order, oid).status == "qc"

    # ---------- کنترل کیفیت: یک رد و دوباره‌کاری ----------
    f.denied(qa, "POST", f"/runs/{rid}/qc", {"result": "pass"}, code=409)              # معیوب بی‌تکلیف دارد
    f.denied(qa, "POST", f"/runs/{rid}/qc", {"result": "fail"}, code=422)              # علت الزامی است
    ok(qa, "POST", f"/runs/{rid}/qc", {"result": "fail", "reason": "درز کج", "defective_qty": 0})
    for user in (qa, prod, sales):
        f.denied(user, "POST", f"/runs/{rid}/decision", {"decision": "rework", "step_code": "sewing"}, code=403)
    after_decision = ok(mgr, "POST", f"/runs/{rid}/decision", {"decision": "rework", "step_code": "sewing"})
    assert after_decision["status"] == "rework" and f.db.get(Order, oid).status == "rework"
    for step in ("sewing", "ironing", "packaging"):
        r = log(step, good=2)
    assert r["status"] == "qc" and f.db.get(Order, oid).status == "qc"
    done = ok(qa, "POST", f"/runs/{rid}/qc", {"result": "pass"})
    assert done["status"] == "completed" and done["final_good"] == 14 and f.db.get(Order, oid).status == "ready"
    assert [c["result"] for c in done["checks"]] == ["fail", "pass"]

    # ---------- تحویل، دریافت وجه، بستن ----------
    stock_fg = {v["sku"]: db.scalar(select(func.coalesce(func.sum(ProductMove.qty), 0)).where(ProductMove.variant_id == v["id"])) for v in (v_l, v_m)}
    assert stock_fg == {"COAT-L-BLK": 10, "COAT-M-BLK": 4}                              # محصول نهایی وارد انبار شد
    f.denied(sales, "POST", f"/orders/{oid}/deliver", {"received_amount": 0}, code=403)
    f.denied(mgr, "POST", f"/orders/{oid}/close", code=409)
    f.denied(mgr, "POST", f"/orders/{oid}/deliver", {"received_amount": 18_000_001}, code=422)
    delivered = ok(mgr, "POST", f"/orders/{oid}/deliver", {"received_amount": 6_000_000})
    assert delivered["status"] == "delivered" and delivered["delivered_amount"] == 18_000_000 and delivered["balance"] == 12_000_000
    stock_after = db.scalar(select(func.coalesce(func.sum(ProductMove.qty), 0)))
    assert stock_after == 0                                                              # همهٔ محصول از انبار خارج شد
    f.denied(mgr, "POST", f"/orders/{oid}/close", code=409)                              # هنوز تسویه نشده
    f.denied(mgr, "POST", f"/orders/{oid}/payments", {"amount": 12_000_001}, code=422)
    ok(f.acct, "POST", f"/orders/{oid}/payments", {"amount": 12_000_000})
    closed = ok(mgr, "POST", f"/orders/{oid}/close")
    assert closed["status"] == "closed" and closed["actions"] == []
    f.denied(mgr, "POST", f"/orders/{oid}/cancel", {"reason": "بعد از بستن"}, code=409)

    # ---------- سفارش دوم: موجودی کافی (materials_check)، حواله، سپس لغو ----------
    for m in (fabric, lining, button):
        ok(wh, "POST", "/stock/receipt", {"material_id": m["id"], "qty": 500, "unit_cost": 10_000})
    o2 = ok(sales, "POST", "/orders", {"customer_id": customer["id"], "due_date": future(20), "items": [{"variant_id": v_l["id"], "qty": 2, "unit_price": 1_500_000}]})
    ok(sales, "POST", f"/orders/{o2['id']}/submit")
    ok(mgr, "POST", f"/orders/{o2['id']}/approve")
    n2 = ok(mgr, "POST", f"/orders/{o2['id']}/material-needs")
    assert n2["sufficient"] is True and n2["status"] == "materials_check"               # حالت استراحتِ materials_check
    before_alloc = {m["id"]: db.scalar(select(func.coalesce(func.sum(MaterialMove.qty), 0)).where(MaterialMove.material_id == m["id"])) for m in (fabric, lining, button)}
    assert ok(wh, "POST", f"/orders/{o2['id']}/allocate")["status"] == "materials_allocated"
    cancelled = ok(mgr, "POST", f"/orders/{o2['id']}/cancel", {"reason": "انصراف مشتری"})
    assert cancelled["status"] == "cancelled"
    after_cancel = {m["id"]: db.scalar(select(func.coalesce(func.sum(MaterialMove.qty), 0)).where(MaterialMove.material_id == m["id"])) for m in (fabric, lining, button)}
    assert after_cancel == before_alloc                                                  # مواد حواله‌شده برگشت خورد

    # ================= بررسی معیارها =================
    # ۱) همهٔ ۱۳ وضعیت سفارش در مسیر دیده شد
    assert order_statuses_seen(db) == set(ORDER_STATUSES)
    # ۲) موجودی منفی نشد و هر حرکت ردی دارد
    assert_ledger_is_sound(db)
    # ۴) هر درخواست تغییردهنده ممیزی داشت (در Flow.call بررسی شد)؛ تعداد کلی را هم گزارش می‌کنیم
    assert len(f.mutations) >= 45 and all(n >= 1 for _, _, n in f.mutations)
    # ۵) گزارش‌ها: بازهٔ ثابت ⇒ همیشه همان عدد؛ خروجی فایل با JSON یکی است؛ داشبورد با گزارش فروش هم‌خوان است
    today = local_today()
    q = f"?from={(today - timedelta(days=1)).isoformat()}&to={(today + timedelta(days=1)).isoformat()}"
    for kind in ("sales", "production", "inventory"):
        first = ok(mgr, "GET", f"/reports/{kind}{q}")
        assert first == ok(mgr, "GET", f"/reports/{kind}{q}") == ok(mgr, "GET", f"/reports/{kind}{q}")
        csv_rows = list(csv.reader(io.StringIO(f.client.get(f"{API}/reports/{kind}{q}&format=csv", headers=auth_headers(mgr)).content.decode("utf-8-sig"))))
        xlsx = load_workbook(io.BytesIO(f.client.get(f"{API}/reports/{kind}{q}&format=xlsx", headers=auth_headers(mgr)).content)).active
        assert len(csv_rows) == len(first["rows"]) + 1 == xlsx.max_row
    sales_report = ok(mgr, "GET", f"/reports/sales{q}")
    assert sales_report["summary"]["orders_count"] == 1 and sales_report["summary"]["sales_amount"] == 18_000_000
    assert sales_report["summary"]["received_amount"] == 18_000_000
    production_report = ok(mgr, "GET", f"/reports/production{q}")["summary"]
    assert (production_report["completed_runs"], production_report["finished_goods"], production_report["qc_pass"], production_report["qc_fail"]) == (1, 14, 1, 1)
    stock = {r["material_id"]: r["stock"] for r in ok(mgr, "GET", "/stock?limit=200")["items"]}
    for row in ok(mgr, "GET", f"/reports/inventory{q}")["rows"]:
        assert row["closing"] == pytest.approx(float(stock[row["material_id"]]))      # بستن بازه = موجودی فعلی
    dash = ok(mgr, "GET", "/dashboard")
    month = ok(mgr, "GET", f"/reports/sales?from={dash['month']['from']}&to={dash['month']['to']}")
    assert dash["cards"]["month_sales"] == month["summary"]["sales_amount"] == 18_000_000
    assert dash["cards"]["open_orders"] == 0 and dash["cards"]["in_production"] == 0
    # ۸) AI خاموش است و سامانه بدون آن کامل کار کرد
    assert settings.ai_enabled is False
    # بدهی و دریافت: سند بدهی تأمین‌کننده و سند دریافت‌های مشتری ثبت شده‌اند (پیش‌نویس تا مرحلهٔ مالی)
    receipts = list(db.scalars(select(FinancialEntry).where(FinancialEntry.type == "receipt", FinancialEntry.order_id == oid)))
    assert sum(r.amount for r in receipts) == 18_000_000 and {r.status for r in receipts} == {"draft"}


def test_unauthenticated_and_unknown_roles_cannot_touch_anything(client):
    """معیار ۳ (لایهٔ پایه): بدون توکن هیچ endpoint اجرا نمی‌شود."""
    for method, url in (("POST", "/orders"), ("POST", "/stock/adjust"), ("POST", "/runs"), ("GET", "/dashboard"), ("GET", "/reports/sales?from=2026-01-01&to=2026-01-02")):
        assert client.request(method, API + url, json={}).status_code == 401, url
