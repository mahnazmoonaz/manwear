from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import (
    AuditLog, Customer, FinancialEntry, Material, MaterialMove, Product, PurchaseOrder, PurchaseOrderItem,
    PurchaseRequest, PurchaseRequestItem, Role, Supplier, User,
)
from app.models.purchasing import PURCHASE_STATUSES
from app.services import inventory, purchasing, seed
from tests.conftest import auth_headers, temp_database
from tests.test_stock import _concurrent, actions, stock_of, world  # noqa: F401  (world = فیکسچر مشترک)

API = "/api/v1"
FABRIC_PRICE, LINING_PRICE, BUTTON_PRICE = 100_000, 50_000, 1_000


def short_order(w):
    """سفارشی که کسری دارد: پارچه ۱۲٫۰۵، آستر ۲۰٫۸ و دکمه ۸۴ کم است؛ وضعیت waiting_purchase."""
    w.receive(w.fabric, 10)
    w.receive(w.lining, 10)
    oid = w.approved_order(10, 4)
    r = w.client.post(f"{API}/orders/{oid}/material-needs", headers=auth_headers(w.mgr)).json()
    assert r["status"] == "waiting_purchase"
    return oid


@pytest.fixture
def buy(world):
    w = world
    w.supplier = w.client.post(f"{API}/suppliers", headers=w.ah, json={"name": "پارچه‌فروشی نور"}).json()
    mh = auth_headers(w.mgr)

    def make_request(oid):
        r = w.client.post(f"{API}/purchase-requests", headers=mh, json={"order_id": oid})
        assert r.status_code == 201, r.text
        return r.json()

    def po_body(req, **over):
        prices = {w.fabric["id"]: FABRIC_PRICE, w.lining["id"]: LINING_PRICE, w.button["id"]: BUTTON_PRICE}
        body = {"request_id": req["id"], "supplier_id": w.supplier["id"],
                "items": [{"material_id": i["material_id"], "unit_price": prices[i["material_id"]]} for i in req["items"]]}
        body.update(over)
        return body

    def make_po(req, **over):
        r = w.client.post(f"{API}/purchase-orders", headers=mh, json=po_body(req, **over))
        assert r.status_code == 201, r.text
        return r.json()

    def approve(po):
        r = w.client.post(f"{API}/purchase-orders/{po['id']}/approve", headers=mh)
        assert r.status_code == 200, r.text
        return r.json()

    def receive(po, qty_by_name, user=None):
        by_name = {i["material_name"]: i for i in po["items"]}
        body = {"items": [{"item_id": by_name[n]["id"], "qty": q} for n, q in qty_by_name.items()]}
        return w.client.post(f"{API}/purchase-orders/{po['id']}/receive", headers=auth_headers(user or w.wh), json=body)

    w.make_request, w.po_body, w.make_po, w.approve, w.receive_po = make_request, po_body, make_po, approve, receive
    return w


# ---------- درخواست خرید از کسری ----------

def test_request_is_built_from_shortfall_only(buy):
    w = buy
    oid = short_order(w)
    req = w.make_request(oid)
    assert req["status"] == "requested" and req["order_id"] == oid and req["purchase_order_id"] is None
    qty = {i["material_name"]: i["qty"] for i in req["items"]}
    assert qty == {"پارچه": pytest.approx(12.05), "آستر": pytest.approx(20.8), "دکمه": 84}
    row = actions(w.db, "purchase_request", "purchase_request.create")[0]
    assert row.user_id == w.mgr.id and row.before is None and len(row.after["items"]) == 3
    assert w.db.get(PurchaseRequest, req["id"]).created_by == w.mgr.id

    # ماده‌ای که کسری ندارد در درخواست نمی‌آید
    w.receive(w.button, 1000)
    oid2 = w.approved_order(1, 0)       # نیاز: پارچه ۱٫۵۷۵ (موجودی ۱۰ ولی ۰ رزرو)، ...
    w.client.post(f"{API}/stock/adjust", headers=w.ah, json={"material_id": w.fabric["id"], "qty": -10, "reason": "تست کسری"})
    w.client.post(f"{API}/orders/{oid2}/material-needs", headers=auth_headers(w.mgr))
    req2 = w.make_request(oid2)
    assert "دکمه" not in {i["material_name"] for i in req2["items"]}


def test_request_rules(buy):
    w = buy
    mh = auth_headers(w.mgr)
    oid = short_order(w)
    req = w.make_request(oid)
    # درخواست باز تکراری
    r = w.client.post(f"{API}/purchase-requests", headers=mh, json={"order_id": oid})
    assert r.status_code == 409 and r.json()["code"] == "request_exists"
    # سفارشی که هنوز approved است
    other = w.approved_order(1, 0)
    r = w.client.post(f"{API}/purchase-requests", headers=mh, json={"order_id": other})
    assert r.status_code == 409 and r.json()["code"] == "order_not_waiting_purchase"
    assert w.client.post(f"{API}/purchase-requests", headers=mh, json={"order_id": 999999}).status_code == 404
    assert w.client.post(f"{API}/purchase-requests", headers=mh, json={}).status_code == 422
    assert w.db.scalar(select(func.count()).select_from(PurchaseRequest)) == 1
    # بعد از تأمین کامل موجودی، سفارش کسری ندارد
    w.client.post(f"{API}/stock/receipt", headers=auth_headers(w.wh), json={"material_id": w.fabric["id"], "qty": 500, "unit_cost": 1})
    # (درخواست باز ماند؛ سفارش جدید با کسری صفر را شبیه‌سازی کنیم)
    w.db.get(PurchaseRequest, req["id"]).status = "payable_recorded"
    w.db.flush()
    for m in (w.lining, w.button):
        w.client.post(f"{API}/stock/receipt", headers=auth_headers(w.wh), json={"material_id": m["id"], "qty": 5000, "unit_cost": 1})
    r = w.client.post(f"{API}/purchase-requests", headers=mh, json={"order_id": oid})
    assert r.status_code == 409 and r.json()["code"] == "no_shortfall"


@pytest.mark.parametrize("role,method,url,expected", [
    ("warehouse", "GET", "/purchase-requests", 200),
    ("warehouse", "GET", "/purchase-orders", 200),
    ("warehouse", "POST", "/purchase-requests", 403),
    ("warehouse", "POST", "/purchase-orders", 403),
    ("warehouse", "POST", "/purchase-orders/1/approve", 403),
    ("sales", "GET", "/purchase-requests", 403),
    ("sales", "GET", "/purchase-orders", 403),
    ("sales", "POST", "/purchase-orders/1/receive", 403),
    ("accountant", "GET", "/purchase-orders", 403),
    ("accountant", "POST", "/purchase-orders/1/receive", 403),
    ("production", "POST", "/purchase-requests", 403),
])
def test_purchasing_permissions(world, make_user, role, method, url, expected):
    user = make_user("u_" + role, role)
    r = world.client.request(method, API + url, headers=auth_headers(user), json={})
    assert r.status_code == expected, r.text


# ---------- سفارش خرید: انتخاب تأمین‌کننده/قیمت و تأیید ----------

def test_purchase_order_creation_rules(buy):
    w = buy
    mh = auth_headers(w.mgr)
    req = w.make_request(short_order(w))
    post = lambda body: w.client.post(f"{API}/purchase-orders", headers=mh, json=body)  # noqa: E731
    base = w.po_body(req)
    items = base["items"]
    bad = [
        {**base, "supplier_id": 999999},
        {**base, "items": items[:-1]},                                   # یک ماده کم
        {**base, "items": items + [items[0]]},                           # ماده تکراری
        {**base, "items": [{**items[0], "unit_price": 0}] + items[1:]},  # قیمت صفر
        {**base, "items": [{**items[0], "qty": 1}] + items[1:]},         # کمتر از مقدار درخواست
        {**base, "items": [{**items[0], "material_id": 999999}] + items[1:]},
        {**base, "items": []},
        {**base, "bogus": 1},
    ]
    for b in bad:
        assert post(b).status_code in (422,), b
    assert w.db.scalar(select(func.count()).select_from(PurchaseOrder)) == 0
    assert post({**base, "request_id": 999999}).status_code == 404
    w.client.delete(f"{API}/suppliers/{w.supplier['id']}", headers=w.ah)
    assert post(base).json()["code"] == "supplier_inactive"
    w.client.patch(f"{API}/suppliers/{w.supplier['id']}", headers=w.ah, json={"is_active": True})

    # مقدار بیشتر از درخواست مجاز است
    more = [{**i, "qty": 50} if i["material_id"] == w.fabric["id"] else i for i in items]
    r = post({**base, "items": more})
    assert r.status_code == 201, r.text
    po = r.json()
    assert po["status"] == "requested" and po["supplier_name"] == "پارچه‌فروشی نور" and po["order_id"] == req["order_id"]
    by_name = {i["material_name"]: i for i in po["items"]}
    assert by_name["پارچه"]["qty"] == 50 and by_name["پارچه"]["line_total"] == 50 * FABRIC_PRICE
    assert by_name["آستر"]["qty"] == pytest.approx(20.8) and by_name["آستر"]["line_total"] == round(20.8 * LINING_PRICE)
    assert po["total_amount"] == sum(i["line_total"] for i in po["items"]) and po["received_amount"] == 0
    assert po["actions"] == ["approve"]                     # مدیر می‌تواند تأیید کند
    assert post(base).json()["code"] == "purchase_order_exists"   # یک سفارش برای هر درخواست
    row = actions(w.db, "purchase_order", "purchase_order.create")[0]
    assert row.user_id == w.mgr.id and row.after["supplier_id"] == w.supplier["id"] and len(row.after["items"]) == 3


def test_approval_needs_permission_and_updates_request(buy):
    w = buy
    req = w.make_request(short_order(w))
    po = w.make_po(req)
    url = f"{API}/purchase-orders/{po['id']}/approve"
    for user in (w.wh, w.sales):
        assert w.client.post(url, headers=auth_headers(user)).status_code == 403
    assert w.db.get(PurchaseOrder, po["id"]).status == "requested"
    # قبل از تأیید دریافت ممکن نیست
    r = w.receive_po(po, {"پارچه": 1})
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"

    done = w.approve(po)
    assert done["status"] == "approved" and done["approved_by"] == w.mgr.id and done["approved_at"]
    assert done["actions"] == ["receive"]
    assert w.client.get(f"{API}/purchase-requests/{req['id']}", headers=w.ah).json()["status"] == "approved"
    row = actions(w.db, "purchase_order", "purchase_order.approve")[0]
    assert row.before["status"] == "requested" and row.after["status"] == "approved" and row.user_id == w.mgr.id
    assert actions(w.db, "purchase_request", "purchase_request.status")[0].after["status"] == "approved"
    # تأیید دوباره
    r = w.client.post(url, headers=auth_headers(w.mgr))
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"
    assert w.client.post(f"{API}/purchase-orders/999999/approve", headers=auth_headers(w.mgr)).status_code == 404


# ---------- دریافت کالا ----------

def test_partial_then_full_receipt_creates_stock_and_payables(buy):
    w = buy
    oid = short_order(w)
    req = w.make_request(oid)
    po = w.approve(w.make_po(req))
    fabric_before = stock_of(w, w.fabric)

    r = w.receive_po(po, {"پارچه": 5})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["status"] == "partially_received"
    fabric = next(i for i in got["items"] if i["material_name"] == "پارچه")
    assert fabric["received_qty"] == 5 and fabric["remaining_qty"] == pytest.approx(7.05)
    assert got["received_amount"] == 5 * FABRIC_PRICE and got["actions"] == ["receive"]
    # رسید انبار با ارجاع به سفارش خرید و قیمت واحد
    move = w.db.scalars(select(MaterialMove).where(MaterialMove.ref_type == "purchase_order")).one()
    assert (move.type, move.qty, move.ref_id, move.unit_cost, move.material_id) == ("receipt", Decimal("5.000"), po["id"], FABRIC_PRICE, w.fabric["id"])
    assert stock_of(w, w.fabric) == fabric_before + 5
    # بدهی تأمین‌کننده همین دریافت (پیش‌نویس تا تأیید مالی)
    entry = w.db.scalars(select(FinancialEntry)).one()
    assert (entry.type, entry.amount, entry.status, entry.supplier_id, entry.order_id) == ("expense", 5 * FABRIC_PRICE, "draft", w.supplier["id"], oid)
    assert w.client.get(f"{API}/purchase-requests/{req['id']}", headers=w.ah).json()["status"] == "partially_received"

    # دریافت بقیه (همهٔ اقلام باقی‌مانده)
    r = w.receive_po(po, {"پارچه": 7.05, "آستر": 20.8, "دکمه": 84})
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "payable_recorded" and done["actions"] == []
    assert all(i["remaining_qty"] == 0 for i in done["items"])
    assert done["received_amount"] == done["total_amount"]
    entries = list(w.db.scalars(select(FinancialEntry).order_by(FinancialEntry.id)))
    assert len(entries) == 2 and sum(e.amount for e in entries) == done["total_amount"]
    assert stock_of(w, w.fabric) == pytest.approx(fabric_before + 12.05)
    assert w.client.get(f"{API}/purchase-requests/{req['id']}", headers=w.ah).json()["status"] == "payable_recorded"

    rows = actions(w.db, "purchase_order", "purchase_order.receive")
    assert [r.after["status"] for r in rows] == ["partially_received", "payable_recorded"]
    assert rows[1].before["status"] == "partially_received" and rows[1].user_id == w.wh.id
    assert rows[1].after["payable_amount"] == entries[1].amount and len(rows[1].after["moves"]) == 3
    assert len(actions(w.db, "material_move", "stock.receipt")) >= 4     # ۲ رسید اولیه + ۴ رسید خرید
    assert len(actions(w.db, "financial_entry", "finance.payable_from_receipt")) == 2


def test_full_receipt_at_once_goes_straight_to_payable_recorded(buy):
    w = buy
    po = w.approve(w.make_po(w.make_request(short_order(w))))
    r = w.receive_po(po, {i["material_name"]: i["qty"] for i in po["items"]})
    assert r.status_code == 200 and r.json()["status"] == "payable_recorded"
    assert w.db.scalar(select(func.count()).select_from(FinancialEntry)) == 1


def test_over_receipt_is_rejected_and_changes_nothing(buy):
    w = buy
    po = w.approve(w.make_po(w.make_request(short_order(w))))
    moves = w.db.scalar(select(func.count()).select_from(MaterialMove))
    stock = stock_of(w, w.fabric)

    r = w.receive_po(po, {"پارچه": 12.051})
    assert r.status_code == 409 and r.json()["code"] == "over_receipt" and "پارچه" in r.json()["message"]
    # یک قلم درست و یک قلم بیشتر از سفارش: هیچ‌کدام اعمال نمی‌شود
    r = w.receive_po(po, {"پارچه": 1, "آستر": 20.801})
    assert r.status_code == 409 and r.json()["code"] == "over_receipt"
    assert w.db.scalar(select(func.count()).select_from(MaterialMove)) == moves
    assert stock_of(w, w.fabric) == stock
    assert w.db.scalar(select(func.count()).select_from(FinancialEntry)) == 0
    assert w.db.scalars(select(PurchaseOrderItem.received_qty)).all() == [0, 0, 0]
    assert w.db.get(PurchaseOrder, po["id"]).status == "approved"

    # بعد از دریافت جزئی، فقط باقی‌مانده قابل دریافت است
    assert w.receive_po(po, {"پارچه": 12}).status_code == 200
    r = w.receive_po(po, {"پارچه": 0.051})
    assert r.status_code == 409 and r.json()["code"] == "over_receipt"
    assert w.receive_po(po, {"پارچه": 0.05}).status_code == 200
    assert w.db.scalar(select(PurchaseOrderItem.received_qty).where(PurchaseOrderItem.material_id == w.fabric["id"])) == Decimal("12.050")


def test_receipt_input_validation_and_closed_order(buy):
    w = buy
    po = w.approve(w.make_po(w.make_request(short_order(w))))
    wh = auth_headers(w.wh)
    url = f"{API}/purchase-orders/{po['id']}/receive"
    item = po["items"][0]["id"]
    for body in ({"items": []}, {}, {"items": [{"item_id": item, "qty": 0}]}, {"items": [{"item_id": item, "qty": -1}]},
                 {"items": [{"item_id": item, "qty": 1.2345}]}, {"items": [{"item_id": item}]}):
        assert w.client.post(url, headers=wh, json=body).status_code == 422, body
    dup = {"items": [{"item_id": item, "qty": 1}, {"item_id": item, "qty": 1}]}
    assert w.client.post(url, headers=wh, json=dup).json()["code"] == "duplicate_item"
    assert w.client.post(url, headers=wh, json={"items": [{"item_id": 999999, "qty": 1}]}).json()["code"] == "item_not_found"
    assert w.client.post(f"{API}/purchase-orders/999999/receive", headers=wh, json={"items": [{"item_id": 1, "qty": 1}]}).status_code == 404
    assert w.receive_po(po, {i["material_name"]: i["qty"] for i in po["items"]}).json()["status"] == "payable_recorded"
    r = w.receive_po(po, {"پارچه": 1})
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"
    assert w.receive_po(po, {"پارچه": 1}, user=w.sales).status_code == 403


# ---------- اتصال به سفارش فروش ----------

def test_after_receipt_order_can_continue_to_materials_allocated(buy):
    w = buy
    mh, wh = auth_headers(w.mgr), auth_headers(w.wh)
    oid = short_order(w)
    detail = w.client.get(f"{API}/orders/{oid}", headers=mh).json()
    assert "request_purchase" in detail["actions"]
    assert "request_purchase" not in w.client.get(f"{API}/orders/{oid}", headers=wh).json()["actions"]
    # هنوز کسری دارد: حواله رد می‌شود
    assert w.client.post(f"{API}/orders/{oid}/allocate", headers=wh).json()["code"] == "insufficient_stock"

    po = w.approve(w.make_po(w.make_request(oid)))
    assert w.receive_po(po, {i["material_name"]: i["qty"] for i in po["items"]}).json()["status"] == "payable_recorded"
    # بررسی دوباره از «در انتظار خرید»؛ مواد کافی و رزرو می‌شود
    r = w.client.post(f"{API}/orders/{oid}/material-needs", headers=mh).json()
    assert r["sufficient"] is True and r["has_reservation"] is True and r["status"] == "waiting_purchase"
    r = w.client.post(f"{API}/orders/{oid}/allocate", headers=wh)
    assert r.status_code == 200 and r.json()["status"] == "materials_allocated"
    # بعد از رسیدن کالا و بسته‌شدن درخواست، درخواست تازه ممکن است ولی این سفارش دیگر waiting_purchase نیست
    assert w.client.post(f"{API}/purchase-requests", headers=mh, json={"order_id": oid}).json()["code"] == "order_not_waiting_purchase"


def test_lists_and_filters(buy):
    w = buy
    mh = auth_headers(w.mgr)
    req = w.make_request(short_order(w))
    po = w.make_po(req)
    reqs = w.client.get(f"{API}/purchase-requests", headers=mh, params={"order_id": req["order_id"]}).json()
    assert reqs["total"] == 1 and reqs["items"][0]["purchase_order_id"] == po["id"] and len(reqs["items"][0]["items"]) == 3
    assert w.client.get(f"{API}/purchase-requests", headers=mh, params={"status": "approved"}).json()["total"] == 0
    assert w.client.get(f"{API}/purchase-requests", headers=mh, params={"status": "bogus"}).status_code == 422
    pos = w.client.get(f"{API}/purchase-orders", headers=mh).json()
    row = pos["items"][0]
    assert pos["total"] == 1 and row["supplier_name"] == "پارچه‌فروشی نور" and row["items_count"] == 3 and row["received_items_count"] == 0
    assert row["total_amount"] == po["total_amount"] and row["status"] == "requested"
    w.approve(po)
    assert w.client.get(f"{API}/purchase-orders", headers=mh, params={"status": "approved"}).json()["total"] == 1
    assert w.client.get(f"{API}/purchase-orders", headers=mh, params={"status": "requested"}).json()["total"] == 0
    assert w.client.get(f"{API}/purchase-orders", headers=mh, params={"status": "bogus"}).status_code == 422
    assert w.client.get(f"{API}/purchase-requests/999999", headers=mh).status_code == 404


# ---------- ماشین وضعیت خرید ----------

PAIRS = [(a, b) for a in PURCHASE_STATUSES for b in PURCHASE_STATUSES]


@pytest.mark.parametrize("src,dst", PAIRS)
def test_every_purchase_status_pair(src, dst):
    allowed = dst in purchasing.TRANSITIONS[src]
    if allowed:
        purchasing.require_transition(src, dst)
    else:
        with pytest.raises(AppError) as exc:
            purchasing.require_transition(src, dst)
        assert exc.value.status_code == 409 and exc.value.code == "invalid_transition"


def test_purchase_flow_matches_spec():
    t = purchasing.TRANSITIONS
    for a, b in zip(["requested", "approved", "partially_received", "received", "payable_recorded"],
                    ["approved", "partially_received", "received", "payable_recorded", None]):
        if b:
            assert b in t[a]
    assert "received" in t["approved"] and t["payable_recorded"] == frozenset()


# ---------- هم‌زمانی: دو دریافت هم‌زمان نمی‌توانند از سفارش بگذرند ----------

def test_two_concurrent_receipts_cannot_exceed_ordered_qty():
    with temp_database() as url:
        engine = create_engine(url)
        with Session(engine) as db:
            seed.run_seed(db)
            role = db.scalar(select(Role).where(Role.name == "warehouse"))
            user = User(username="w", password_hash="x", full_name="w", role_id=role.id)
            supplier, fabric, customer = Supplier(name="s"), Material(name="پارچه", unit="متر", min_stock=0), Customer(name="c")
            db.add_all([user, supplier, fabric, customer])
            db.flush()
            req = PurchaseRequest(order_id=None, status="approved")
            db.add(req)
            db.flush()
            po = PurchaseOrder(request_id=req.id, supplier_id=supplier.id, status="approved")
            db.add(po)
            db.flush()
            item = PurchaseOrderItem(purchase_order_id=po.id, material_id=fabric.id, qty=Decimal("10"), unit_price=100)
            db.add(item)
            db.commit()
            ids = (user.id, po.id, item.id, fabric.id)
        engine.dispose()
        user_id, po_id, item_id, fabric_id = ids
        actor = SimpleNamespace(id=user_id)
        line = [{"item_id": item_id, "qty": Decimal("10")}]
        res = _concurrent(url, lambda db: purchasing.receive(db, actor, None, po_id, line), lambda db: purchasing.receive(db, actor, None, po_id, line))
        assert sum(isinstance(r, dict) for r in res) == 1 and sum(isinstance(r, AppError) for r in res) == 1, res
        engine = create_engine(url)
        with Session(engine) as db:
            assert inventory.stock_of(db, fabric_id) == Decimal("10")
            assert db.scalar(select(func.count()).select_from(FinancialEntry)) == 1
        engine.dispose()
