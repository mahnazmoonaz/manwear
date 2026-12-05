from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.errors import AppError
from app.models import AuditLog, Customer, Order, OrderItem
from app.models.orders import ORDER_STATUSES
from app.services import orders as orders_service
from tests.conftest import auth_headers

API = "/api/v1"


def future(days=10) -> str:
    return (datetime.now(timezone.utc).date() + timedelta(days=days)).isoformat()


def audits(db, action=None):
    q = select(AuditLog).where(AuditLog.entity == "order").order_by(AuditLog.id)
    if action:
        q = q.where(AuditLog.action == action)
    return list(db.scalars(q))


@pytest.fixture
def admin(make_user):
    return make_user("boss", "admin")


@pytest.fixture
def mgr(make_user):
    return make_user("mgr", "manager")


@pytest.fixture
def sales(make_user):
    return make_user("seller", "sales")


@pytest.fixture
def setup(client, admin):
    """مشتری و دو نوع محصول فعال."""
    h = auth_headers(admin)
    cust = client.post(f"{API}/customers", headers=h, json={"name": "علی رضایی"}).json()
    prod = client.post(f"{API}/products", headers=h, json={"name": "کت"}).json()
    v1 = client.post(f"{API}/products/{prod['id']}/variants", headers=h, json={"size": "L", "color": "مشکی", "sku": "C-L-B"}).json()
    v2 = client.post(f"{API}/products/{prod['id']}/variants", headers=h, json={"size": "M", "color": "سرمه‌ای", "sku": "C-M-N"}).json()
    return {"customer": cust, "product": prod, "v1": v1, "v2": v2}


def body(setup, **over):
    data = {
        "customer_id": setup["customer"]["id"],
        "due_date": future(),
        "note": "فوری",
        "items": [
            {"variant_id": setup["v1"]["id"], "qty": 10, "unit_price": 1_000_000},
            {"variant_id": setup["v2"]["id"], "qty": 5, "unit_price": 2_000_000},
        ],
    }
    data.update(over)
    return data


def make_order(client, user, setup, **over):
    r = client.post(f"{API}/orders", headers=auth_headers(user), json=body(setup, **over))
    assert r.status_code == 201, r.text
    return r.json()


# ---------- ثبت سفارش و اعتبارسنجی ----------

def test_create_order_totals_audit_and_defaults(client, seeded, sales, setup):
    o = make_order(client, sales, setup)
    assert o["status"] == "draft" and o["total_price"] == 10 * 1_000_000 + 5 * 2_000_000
    assert o["customer_name"] == "علی رضایی" and len(o["items"]) == 2
    assert o["items"][0]["sku"] == "C-L-B" and o["items"][0]["line_total"] == 10_000_000
    assert o["actions"] == ["edit", "submit"]
    (row,) = audits(seeded)
    assert (row.action, row.user_id, row.before) == ("order.create", sales.id, None)
    assert row.after["status"] == "draft" and len(row.after["items"]) == 2
    assert seeded.get(Order, o["id"]).created_by == sales.id


def test_create_order_required_fields_and_rules(client, seeded, sales, setup, admin):
    h = auth_headers(sales)
    count = seeded.scalar(select(func.count()).select_from(Order))
    good_item = {"variant_id": setup["v1"]["id"], "qty": 1, "unit_price": 100}
    bad_bodies = [
        {},
        body(setup, customer_id=None),
        body(setup, due_date=None),
        body(setup, due_date="2000-01-01"),
        body(setup, items=[]),
        body(setup, items=[{**good_item, "qty": 0}]),
        body(setup, items=[{**good_item, "qty": -2}]),
        body(setup, items=[{**good_item, "unit_price": 0}]),
        body(setup, items=[{"variant_id": setup["v1"]["id"], "qty": 1}]),
        body(setup, items=[good_item, good_item]),  # نوع تکراری
        body(setup, customer_id=999999),
        body(setup, items=[{**good_item, "variant_id": 999999}]),
        body(setup, bogus=1),
    ]
    for b in bad_bodies:
        r = client.post(f"{API}/orders", headers=h, json=b)
        assert r.status_code == 422, b
    assert seeded.scalar(select(func.count()).select_from(Order)) == count
    assert audits(seeded) == []

    # مشتری یا نوع غیرفعال
    ah = auth_headers(admin)
    client.delete(f"{API}/customers/{setup['customer']['id']}", headers=ah)
    assert client.post(f"{API}/orders", headers=h, json=body(setup)).json()["code"] == "customer_inactive"
    client.patch(f"{API}/customers/{setup['customer']['id']}", headers=ah, json={"is_active": True})
    client.delete(f"{API}/products/{setup['product']['id']}/variants/{setup['v1']['id']}", headers=ah)
    assert client.post(f"{API}/orders", headers=h, json=body(setup)).json()["code"] == "variant_inactive"


def test_update_draft_replaces_items_and_noop_is_not_audited(client, seeded, sales, setup):
    o = make_order(client, sales, setup)
    h = auth_headers(sales)
    r = client.patch(f"{API}/orders/{o['id']}", headers=h, json={
        "due_date": future(20), "items": [{"variant_id": setup["v2"]["id"], "qty": 3, "unit_price": 500}],
    })
    assert r.status_code == 200
    assert r.json()["total_price"] == 1500 and [i["sku"] for i in r.json()["items"]] == ["C-M-N"]
    assert seeded.scalar(select(func.count()).select_from(OrderItem).where(OrderItem.order_id == o["id"])) == 1
    row = audits(seeded, "order.update")[0]
    assert len(row.before["items"]) == 2 and len(row.after["items"]) == 1
    assert row.before["total_price"] == 20_000_000 and row.after["total_price"] == 1500

    n = len(audits(seeded))
    same = {"items": [{"variant_id": setup["v2"]["id"], "qty": 3, "unit_price": 500}], "note": "فوری"}
    assert client.patch(f"{API}/orders/{o['id']}", headers=h, json=same).status_code == 200
    assert len(audits(seeded)) == n
    assert client.patch(f"{API}/orders/{o['id']}", headers=h, json={"items": None}).status_code == 422
    assert client.patch(f"{API}/orders/{o['id']}", headers=h, json={"items": []}).status_code == 422


def test_only_draft_is_editable(client, sales, mgr, setup):
    o = make_order(client, sales, setup)
    client.post(f"{API}/orders/{o['id']}/submit", headers=auth_headers(sales))
    r = client.patch(f"{API}/orders/{o['id']}", headers=auth_headers(sales), json={"note": "x"})
    assert r.status_code == 409 and r.json()["code"] == "order_not_editable"


# ---------- ماشین وضعیت (واحد) ----------

PAIRS = [(a, b) for a in ORDER_STATUSES for b in ORDER_STATUSES]


@pytest.mark.parametrize("src,dst", PAIRS)
def test_every_status_pair(seeded, make_user, src, dst):
    user = make_user("tester", "manager")
    customer = Customer(name="مشتری")
    seeded.add(customer)
    seeded.flush()
    order = Order(customer_id=customer.id, status=src)
    seeded.add(order)
    seeded.flush()

    if dst in orders_service.TRANSITIONS[src]:
        orders_service.change_status(seeded, user, None, order.id, dst, "order.test")
        seeded.refresh(order)
        assert order.status == dst
        (row,) = audits(seeded, "order.test")
        assert row.before["status"] == src and row.after["status"] == dst and row.user_id == user.id
    else:
        with pytest.raises(AppError) as exc:
            orders_service.change_status(seeded, user, None, order.id, dst, "order.test")
        assert exc.value.status_code == 409 and exc.value.code == "invalid_transition"
        seeded.refresh(order)
        assert order.status == src
        assert audits(seeded, "order.test") == []


def test_transition_table_follows_spec_flow():
    t = orders_service.TRANSITIONS
    path = ["draft", "pending_approval", "approved", "materials_check", "waiting_purchase", "materials_allocated",
            "in_production", "qc", "rework", "in_production", "qc", "ready", "delivered", "closed"]
    for a, b in zip(path, path[1:]):
        assert b in t[a], f"{a} → {b}"
    assert "materials_allocated" in t["materials_check"]  # مواد کافی: بدون خرید
    assert t["closed"] == frozenset() and t["cancelled"] == frozenset()
    # لغو فقط قبل از in_production
    can_cancel = {s for s in ORDER_STATUSES if "cancelled" in t[s]}
    assert can_cancel == {"draft", "pending_approval", "approved", "materials_check", "waiting_purchase", "materials_allocated"}


# ---------- جریان API: ارسال، تأیید، لغو ----------

def test_submit_and_approve_flow_with_price_override(client, seeded, sales, mgr, setup):
    o = make_order(client, sales, setup)
    oid = o["id"]
    s = client.post(f"{API}/orders/{oid}/submit", headers=auth_headers(sales))
    assert s.status_code == 200 and s.json()["status"] == "pending_approval"
    assert s.json()["actions"] == []  # فروش دیگر کاری ندارد
    assert s.json()["next_statuses"] == ["approved", "cancelled"]

    # فروش اجازه تأیید ندارد
    r = client.post(f"{API}/orders/{oid}/approve", headers=auth_headers(sales))
    assert r.status_code == 403 and r.json()["code"] == "forbidden"
    assert seeded.get(Order, oid).status == "pending_approval"

    item_id = o["items"][0]["id"]
    r = client.post(f"{API}/orders/{oid}/approve", headers=auth_headers(mgr), json={
        "due_date": future(30), "items": [{"item_id": item_id, "unit_price": 900_000}],
    })
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["status"] == "approved" and a["price_approved_by"] == mgr.id and a["price_approved_at"]
    assert a["total_price"] == 10 * 900_000 + 5 * 2_000_000
    assert a["due_date"] == future(30)
    assert "cancel" in a["actions"] and "approve" not in a["actions"]

    row = audits(seeded, "order.approve")[0]
    assert row.user_id == mgr.id
    assert row.before["status"] == "pending_approval" and row.after["status"] == "approved"
    assert row.before["total_price"] == 20_000_000 and row.after["total_price"] == 19_000_000
    assert [a.action for a in audits(seeded)] == ["order.create", "order.submit", "order.approve"]


def test_approve_without_body_keeps_values(client, sales, mgr, setup):
    o = make_order(client, sales, setup)
    client.post(f"{API}/orders/{o['id']}/submit", headers=auth_headers(sales))
    r = client.post(f"{API}/orders/{o['id']}/approve", headers=auth_headers(mgr))
    assert r.status_code == 200 and r.json()["total_price"] == o["total_price"] and r.json()["due_date"] == o["due_date"]


def test_invalid_actions_are_rejected_with_409_and_leave_no_trace(client, seeded, sales, mgr, setup):
    o = make_order(client, sales, setup)
    oid = o["id"]
    n = len(audits(seeded))
    # تأیید پیش‌نویس
    r = client.post(f"{API}/orders/{oid}/approve", headers=auth_headers(mgr))
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"
    client.post(f"{API}/orders/{oid}/submit", headers=auth_headers(sales))
    n += 1
    # ارسال دوباره
    r = client.post(f"{API}/orders/{oid}/submit", headers=auth_headers(sales))
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"
    # تأیید با قلم یا تاریخ نامعتبر
    r = client.post(f"{API}/orders/{oid}/approve", headers=auth_headers(mgr), json={"items": [{"item_id": 999999, "unit_price": 5}]})
    assert r.status_code == 422 and r.json()["code"] == "item_not_found"
    r = client.post(f"{API}/orders/{oid}/approve", headers=auth_headers(mgr), json={"due_date": "2000-01-01"})
    assert r.status_code == 422
    r = client.post(f"{API}/orders/{oid}/approve", headers=auth_headers(mgr), json={"items": [{"item_id": o["items"][0]["id"], "unit_price": 0}]})
    assert r.status_code == 422
    assert seeded.get(Order, oid).status == "pending_approval"
    assert len(audits(seeded)) == n
    # تأیید دوباره بعد از تأیید
    client.post(f"{API}/orders/{oid}/approve", headers=auth_headers(mgr))
    assert client.post(f"{API}/orders/{oid}/approve", headers=auth_headers(mgr)).json()["code"] == "invalid_transition"
    assert client.get(f"{API}/orders/999999", headers=auth_headers(mgr)).json()["code"] == "order_not_found"
    assert client.post(f"{API}/orders/999999/approve", headers=auth_headers(mgr)).status_code == 404


def test_cancel_rules(client, seeded, sales, mgr, setup):
    o = make_order(client, sales, setup)
    oid = o["id"]
    # فروش مجوز لغو ندارد
    assert client.post(f"{API}/orders/{oid}/cancel", headers=auth_headers(sales), json={"reason": "اشتباه"}).status_code == 403
    # علت الزامی است
    for bad in ({}, {"reason": ""}, {"reason": "  "}, {"reason": "x"}):
        assert client.post(f"{API}/orders/{oid}/cancel", headers=auth_headers(mgr), json=bad).status_code == 422
    assert seeded.get(Order, oid).status == "draft"

    r = client.post(f"{API}/orders/{oid}/cancel", headers=auth_headers(mgr), json={"reason": "انصراف مشتری"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled" and r.json()["actions"] == []
    row = audits(seeded, "order.cancel")[0]
    assert row.before["status"] == "draft" and row.after["status"] == "cancelled" and row.after["reason"] == "انصراف مشتری"
    assert row.user_id == mgr.id
    # بعد از لغو هیچ کاری ممکن نیست
    assert client.post(f"{API}/orders/{oid}/submit", headers=auth_headers(sales)).status_code == 409
    assert client.post(f"{API}/orders/{oid}/cancel", headers=auth_headers(mgr), json={"reason": "دوباره"}).status_code == 409
    assert client.patch(f"{API}/orders/{oid}", headers=auth_headers(sales), json={"note": "x"}).status_code == 409


@pytest.mark.parametrize("status", ["in_production", "qc", "rework", "ready", "delivered", "closed"])
def test_cancel_not_allowed_from_production_onward(client, seeded, sales, mgr, setup, status):
    o = make_order(client, sales, setup)
    order = seeded.get(Order, o["id"])
    order.status = status
    seeded.flush()
    r = client.post(f"{API}/orders/{o['id']}/cancel", headers=auth_headers(mgr), json={"reason": "تست"})
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"
    assert "cancel" not in client.get(f"{API}/orders/{o['id']}", headers=auth_headers(mgr)).json()["actions"]
    assert audits(seeded, "order.cancel") == []


@pytest.mark.parametrize("status", ["approved", "materials_check", "waiting_purchase", "materials_allocated"])
def test_cancel_allowed_between_approval_and_production(client, seeded, sales, mgr, setup, status):
    o = make_order(client, sales, setup)
    seeded.get(Order, o["id"]).status = status
    seeded.flush()
    assert "cancel" in client.get(f"{API}/orders/{o['id']}", headers=auth_headers(mgr)).json()["actions"]
    r = client.post(f"{API}/orders/{o['id']}/cancel", headers=auth_headers(mgr), json={"reason": "تست"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"


def test_actions_depend_on_status_and_permission(client, seeded, sales, mgr, setup):
    o = make_order(client, sales, setup)
    get = lambda u: client.get(f"{API}/orders/{o['id']}", headers=auth_headers(u)).json()  # noqa: E731
    assert get(sales)["actions"] == ["edit", "submit"]
    assert get(mgr)["actions"] == ["edit", "submit", "cancel"]
    client.post(f"{API}/orders/{o['id']}/submit", headers=auth_headers(sales))
    assert get(sales)["actions"] == []
    assert get(mgr)["actions"] == ["approve", "cancel"]


# ---------- فهرست و مجوزها ----------

def test_list_filters_and_pagination(client, sales, mgr, setup):
    ids = [make_order(client, sales, setup)["id"] for _ in range(3)]
    client.post(f"{API}/orders/{ids[0]}/submit", headers=auth_headers(sales))
    h = auth_headers(mgr)
    page = client.get(f"{API}/orders", headers=h, params={"limit": 2}).json()
    assert page["total"] == 3 and len(page["items"]) == 2 and page["items"][0]["id"] == ids[2]  # جدیدترین اول
    assert page["items"][0]["customer_name"] == "علی رضایی" and page["items"][0]["items_count"] == 2
    assert client.get(f"{API}/orders", headers=h, params={"status": "pending_approval"}).json()["total"] == 1
    assert client.get(f"{API}/orders", headers=h, params={"status": "draft"}).json()["total"] == 2
    assert client.get(f"{API}/orders", headers=h, params={"q": "رضایی"}).json()["total"] == 3
    assert client.get(f"{API}/orders", headers=h, params={"q": "نامی-که-نیست"}).json()["total"] == 0
    assert client.get(f"{API}/orders", headers=h, params={"q": str(ids[1])}).json()["items"][0]["id"] == ids[1]
    assert client.get(f"{API}/orders", headers=h, params={"customer_id": setup["customer"]["id"]}).json()["total"] == 3
    assert client.get(f"{API}/orders", headers=h, params={"status": "bogus"}).status_code == 422


@pytest.mark.parametrize("role,method,url,payload,expected", [
    ("warehouse", "GET", "/orders", None, 200),
    ("production", "GET", "/orders", None, 200),
    ("quality", "GET", "/orders", None, 200),
    ("accountant", "GET", "/orders", None, 200),
    ("warehouse", "POST", "/orders", {}, 403),
    ("quality", "POST", "/orders/1/submit", None, 403),
    ("accountant", "PATCH", "/orders/1", {"note": "x"}, 403),
    ("production", "POST", "/orders/1/approve", None, 403),
    ("sales", "POST", "/orders/1/approve", None, 403),
    ("sales", "POST", "/orders/1/cancel", {"reason": "تست"}, 403),
    ("warehouse", "POST", "/orders/1/cancel", {"reason": "تست"}, 403),
])
def test_order_permissions_server_side(client, make_user, role, method, url, payload, expected):
    user = make_user("u_" + role, role)
    r = client.request(method, API + url, headers=auth_headers(user), json=payload)
    assert r.status_code == expected, r.text
