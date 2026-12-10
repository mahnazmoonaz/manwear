import pytest
from sqlalchemy import func, select

from app.models import FinancialEntry, Order, ProductMove
from tests.conftest import auth_headers
from tests.test_production import shop  # noqa: F401
from tests.test_stock import actions, world  # noqa: F401

API = "/api/v1"
STEPS = ["cutting", "sewing", "ironing", "packaging"]


def ready_order(w, produced=14, q1=10, q2=4):
    """سفارش آمادهٔ تحویل؛ produced = تعداد سالمِ نهایی (کمتر از سفارش یعنی بقیه ضایعات شده)."""
    oid = w.allocated_order(q1, q2)
    _, run = w.start(oid)
    rid = run["id"]
    scrap = q1 + q2 - produced
    for i, step in enumerate(STEPS):
        kw = {"good": produced, "scrap": scrap} if i == 0 else {"good": produced}
        assert w.log(rid, step, **kw).status_code == 200
    assert w.qc(rid, "pass").status_code == 200
    assert w.order_status(oid) == "ready"
    return oid


def deliver(w, oid, received=0, user=None, note=None):
    body = {"received_amount": received}
    if note:
        body["note"] = note
    return w.client.post(f"{API}/orders/{oid}/deliver", headers=auth_headers(user or w.mgr), json=body)


def pay(w, oid, amount, user=None):
    return w.client.post(f"{API}/orders/{oid}/payments", headers=auth_headers(user or w.mgr), json={"amount": amount})


def product_stock(w):
    from app.services import inventory
    return {v["sku"]: inventory.product_stock(w.db, v["id"]) for v in (w.v1, w.v2)}


@pytest.fixture
def acct(shop, make_user):
    shop.acct = make_user("acct", "accountant")
    return shop


def test_deliver_moves_stock_out_and_records_receipt(shop):
    w = shop
    oid = ready_order(w)
    detail = w.client.get(f"{API}/orders/{oid}", headers=auth_headers(w.mgr)).json()
    assert detail["status"] == "ready" and "deliver" in detail["actions"]
    assert {(l["sku"], l["qty"]) for l in detail["to_deliver"]} == {("C-L-B", 10), ("C-M-B", 4)}
    assert detail["delivered_amount"] is None and detail["delivered_at"] is None
    assert product_stock(w) == {"C-L-B": 10, "C-M-B": 4}

    r = deliver(w, oid, received=5_000_000, note="چک اول")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "delivered" and d["delivered_at"]
    assert (d["delivered_amount"], d["received_amount"], d["balance"]) == (14_000_000, 5_000_000, 9_000_000)
    assert d["to_deliver"] == [] and "deliver" not in d["actions"]
    assert d["actions"] == ["record_payment"]
    assert product_stock(w) == {"C-L-B": 0, "C-M-B": 0}
    moves = list(w.db.scalars(select(ProductMove).where(ProductMove.type == "delivery")))
    assert len(moves) == 2 and all(m.ref_type == "order" and m.ref_id == oid and m.qty < 0 for m in moves)
    entry = w.db.scalars(select(FinancialEntry).where(FinancialEntry.type == "receipt")).one()
    assert (entry.type, entry.amount, entry.status, entry.order_id, entry.customer_id) == ("receipt", 5_000_000, "draft", oid, w.customer["id"])
    # فروش همین تحویل هم به‌صورت سند پیش‌نویس ثبت می‌شود (بدهکار شدن مشتری)
    sale = w.db.scalars(select(FinancialEntry).where(FinancialEntry.type == "income")).one()
    assert (sale.amount, sale.status, sale.order_id, sale.customer_id) == (14_000_000, "draft", oid, w.customer["id"])
    assert "چک اول" in entry.description
    row = actions(w.db, "order", "order.deliver")[0]
    assert row.user_id == w.mgr.id and row.before["status"] == "ready" and row.after["status"] == "delivered"
    assert row.after["delivered_amount"] == 14_000_000 and row.after["receipt_entry_id"] == entry.id and row.after["sale_entry_id"] == sale.id
    assert len(actions(w.db, "product_move", "product_stock.delivery")) == 2
    assert w.db.get(Order, oid).delivered_at is not None


def test_deliver_rules_and_permissions(shop):
    w = shop
    oid = ready_order(w)
    for user in (w.wh, w.sales, w.prod, w.qa):
        assert deliver(w, oid, user=user).status_code == 403
    assert w.order_status(oid) == "ready" and product_stock(w) == {"C-L-B": 10, "C-M-B": 4}
    # بیش از مبلغ قابل‌دریافت
    r = deliver(w, oid, received=14_000_001)
    assert r.status_code == 422 and r.json()["code"] == "overpayment"
    assert w.client.post(f"{API}/orders/{oid}/deliver", headers=auth_headers(w.mgr), json={"received_amount": -1}).status_code == 422
    assert w.client.post(f"{API}/orders/{oid}/deliver", headers=auth_headers(w.mgr), json={"bogus": 1}).status_code == 422
    assert w.order_status(oid) == "ready" and w.db.scalar(select(func.count()).select_from(FinancialEntry)) == 0
    # تحویل نسیه (بدون مبلغ) و بدون بدنه هم مجاز است
    r = w.client.post(f"{API}/orders/{oid}/deliver", headers=auth_headers(w.mgr))
    assert r.status_code == 200 and r.json()["received_amount"] == 0 and r.json()["balance"] == 14_000_000
    assert w.db.scalar(select(func.count()).select_from(FinancialEntry).where(FinancialEntry.type == "receipt")) == 0   # دریافتی نیست
    assert w.db.scalar(select(func.count()).select_from(FinancialEntry).where(FinancialEntry.type == "income")) == 1    # ولی فروش ثبت شد
    # تحویل دوباره
    r = deliver(w, oid)
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"


def test_deliver_only_from_ready_and_needs_goods(shop):
    w = shop
    oid = w.approved_order(10, 4)
    r = deliver(w, oid)
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"
    # وضعیت ready بدون محصول تولیدشده در انبار
    w.db.get(Order, oid).status = "ready"
    w.db.flush()
    r = deliver(w, oid)
    assert r.status_code == 409 and r.json()["code"] == "nothing_to_deliver"
    assert w.order_status(oid) == "ready" and w.db.scalar(select(func.count()).select_from(ProductMove).where(ProductMove.type == "delivery")) == 0


def test_short_production_delivers_and_bills_actual_quantity(shop):
    w = shop
    oid = ready_order(w, produced=13)             # ۱ قطعه ضایعات شد
    d = w.client.get(f"{API}/orders/{oid}", headers=auth_headers(w.mgr)).json()
    assert {(l["sku"], l["qty"], l["ordered_qty"]) for l in d["to_deliver"]} == {("C-L-B", 10, 10), ("C-M-B", 3, 4)}
    r = deliver(w, oid).json()
    assert r["delivered_amount"] == 13_000_000 and r["total_price"] == 14_000_000    # مبلغ سفارش ثابت؛ مبلغ تحویل واقعی
    assert product_stock(w) == {"C-L-B": 0, "C-M-B": 0}


def test_payments_and_closing(acct):
    w = acct
    oid = ready_order(w)
    deliver(w, oid, received=4_000_000)
    ah = auth_headers(w.acct)
    # حسابدار دریافت ثبت می‌کند ولی تحویل/بستن ندارد
    d = w.client.get(f"{API}/orders/{oid}", headers=ah).json()
    assert d["actions"] == ["record_payment"] and d["balance"] == 10_000_000
    # بستن با مانده رد می‌شود
    r = w.client.post(f"{API}/orders/{oid}/close", headers=auth_headers(w.mgr))
    assert r.status_code == 409 and r.json()["code"] == "unpaid_balance"
    assert w.order_status(oid) == "delivered"
    # بیش از مانده / مبلغ نامعتبر / بدون مجوز
    assert pay(w, oid, 10_000_001, user=w.acct).json()["code"] == "overpayment"
    for bad in (0, -5):
        assert pay(w, oid, bad, user=w.acct).status_code == 422
    assert pay(w, oid, 1, user=w.sales).status_code == 403
    assert pay(w, oid, 1, user=w.wh).status_code == 403
    r = pay(w, oid, 6_000_000, user=w.acct)
    assert r.status_code == 201 and r.json()["balance"] == 4_000_000 and r.json()["actions"] == ["record_payment"]
    r = pay(w, oid, 4_000_000, user=w.acct)
    assert r.json()["balance"] == 0 and r.json()["received_amount"] == 14_000_000
    assert "record_payment" not in r.json()["actions"]
    assert w.client.post(f"{API}/orders/{oid}/close", headers=ah).status_code == 403      # حسابدار order:deliver ندارد
    assert w.db.scalar(select(func.count()).select_from(FinancialEntry).where(FinancialEntry.type == "receipt")) == 3
    row = actions(w.db, "financial_entry", "finance.receipt_from_order")
    assert len(row) == 3 and row[-1].user_id == w.acct.id

    assert w.client.get(f"{API}/orders/{oid}", headers=auth_headers(w.mgr)).json()["actions"] == ["close"]
    closed = w.client.post(f"{API}/orders/{oid}/close", headers=auth_headers(w.mgr))
    assert closed.status_code == 200 and closed.json()["status"] == "closed" and closed.json()["actions"] == []
    assert closed.json()["balance"] == 0
    row = actions(w.db, "order", "order.close")[0]
    assert row.before["status"] == "delivered" and row.after["status"] == "closed" and row.user_id == w.mgr.id
    # بعد از بستن
    assert w.client.post(f"{API}/orders/{oid}/close", headers=auth_headers(w.mgr)).json()["code"] == "invalid_transition"
    assert pay(w, oid, 1, user=w.acct).json()["code"] == "order_not_delivered"
    assert w.client.post(f"{API}/orders/{oid}/cancel", headers=auth_headers(w.mgr), json={"reason": "تست"}).json()["code"] == "invalid_transition"


def test_payment_and_close_require_right_state(shop):
    w = shop
    oid = ready_order(w)
    assert pay(w, oid, 100).json()["code"] == "order_not_delivered"                         # هنوز تحویل نشده
    r = w.client.post(f"{API}/orders/{oid}/close", headers=auth_headers(w.mgr))
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"
    assert w.client.post(f"{API}/orders/999999/deliver", headers=auth_headers(w.mgr)).status_code == 404
    assert w.client.post(f"{API}/orders/999999/payments", headers=auth_headers(w.mgr), json={"amount": 1}).status_code == 404
    assert w.client.post(f"{API}/orders/999999/close", headers=auth_headers(w.mgr)).status_code == 404


def test_full_order_lifecycle_to_closed(shop):
    w = shop
    oid = ready_order(w)
    assert deliver(w, oid, received=14_000_000).json()["status"] == "delivered"
    assert w.client.get(f"{API}/orders/{oid}", headers=auth_headers(w.mgr)).json()["actions"] == ["close"]   # تسویه در همان تحویل
    assert w.client.post(f"{API}/orders/{oid}/close", headers=auth_headers(w.mgr)).json()["status"] == "closed"
    seq = [a.action for a in actions(w.db, "order") if a.action in (
        "order.create", "order.submit", "order.approve", "order.material_check", "order.allocate", "order.start_production",
        "order.to_qc", "order.ready", "order.deliver", "order.close")]
    assert seq == ["order.create", "order.submit", "order.approve", "order.material_check", "order.allocate",
                   "order.start_production", "order.to_qc", "order.ready", "order.deliver", "order.close"]
