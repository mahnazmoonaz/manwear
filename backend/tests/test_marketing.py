from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.models import (
    AuditLog, Campaign, Customer, Lead, Order, OrderItem, Product, ProductMove, ProductVariant, Quote,
)
from tests.conftest import auth_headers

API = "/api/v1"
UTC = timezone.utc


def future(days=10) -> str:
    return (datetime.now(UTC).date() + timedelta(days=days)).isoformat()


@pytest.fixture
def w(client, seeded, make_user):
    o = type("W", (), {})()
    o.db, o.client = seeded, client
    o.mgr, o.sales = make_user("mgr", "manager"), make_user("seller", "sales")
    o.wh, o.acct = make_user("wh", "warehouse"), make_user("acct", "accountant")
    o.customer = Customer(name="علی رضایی")
    o.coat, o.pants = Product(name="کت"), Product(name="شلوار")
    seeded.add_all([o.customer, o.coat, o.pants])
    seeded.flush()
    o.v1 = ProductVariant(product_id=o.coat.id, size="L", color="مشکی", sku="C-L")
    o.v2 = ProductVariant(product_id=o.pants.id, size="M", color="سرمه‌ای", sku="P-M")
    seeded.add_all([o.v1, o.v2])
    seeded.flush()
    return o


def call(w, method, path, user=None, **kw):
    return getattr(w.client, method)(f"{API}{path}", headers=auth_headers(user or w.sales), **kw)


def items(w):
    return [{"variant_id": w.v1.id, "qty": 10, "unit_price": 1_000_000}, {"variant_id": w.v2.id, "qty": 5, "unit_price": 2_000_000}]


def audits(db, entity, action=None):
    q = select(AuditLog).where(AuditLog.entity == entity).order_by(AuditLog.id)
    if action:
        q = q.where(AuditLog.action == action)
    return list(db.scalars(q))


def new_lead(w, contact="09121234567", source="اینستاگرام"):
    r = call(w, "post", "/leads", json={"contact": contact, "source": source})
    assert r.status_code == 201, r.text
    return r.json()


# ---------- سرنخ ----------

def test_lead_create_update_and_audit(w):
    lead = new_lead(w)
    assert lead["status"] == "new" and lead["source"] == "اینستاگرام"
    r = call(w, "patch", f"/leads/{lead['id']}", json={"source": "معرفی دوستان"})
    assert r.status_code == 200 and r.json()["source"] == "معرفی دوستان"
    assert [a.action for a in audits(w.db, "lead")] == ["lead.create", "lead.update"]
    assert call(w, "patch", f"/leads/{lead['id']}", json={"contact": None}).status_code == 422
    assert call(w, "post", "/leads", json={"contact": "x"}).status_code == 422
    assert len(call(w, "get", "/leads", params={"q": "0912"}).json()["items"]) == 1


def test_lead_follow_up_transitions(w):
    lead = new_lead(w)
    path = f"/leads/{lead['id']}/status"
    assert call(w, "post", path, json={"status": "following"}).json()["status"] == "following"
    assert call(w, "post", path, json={"status": "new"}).status_code == 409          # برگشت به جدید مجاز نیست
    assert call(w, "post", path, json={"status": "converted"}).status_code == 422    # فقط با تبدیل پیش‌فاکتور
    assert call(w, "post", path, json={"status": "lost"}).json()["status"] == "lost"
    assert call(w, "post", path, json={"status": "following"}).json()["status"] == "following"  # بازگشایی
    row = audits(w.db, "lead", "lead.status")[0]
    assert row.before["status"] == "new" and row.after["status"] == "following"


# ---------- پیش‌فاکتور ----------

def test_quote_totals_and_lead_becomes_quoted(w):
    lead = new_lead(w)
    r = call(w, "post", "/quotes", json={"lead_id": lead["id"], "items": items(w)})
    assert r.status_code == 201, r.text
    q = r.json()
    assert q["total"] == 10 * 1_000_000 + 5 * 2_000_000 and q["status"] == "draft"
    assert q["party_name"] == "09121234567" and q["items"][0]["line_total"] == 10_000_000
    assert q["actions"] == ["edit", "send"]
    assert call(w, "get", f"/leads/{lead['id']}").json()["status"] == "quoted"
    assert [a.action for a in audits(w.db, "quote")] == ["quote.create"]


def test_quote_validation(w):
    assert call(w, "post", "/quotes", json={"items": items(w)}).status_code == 422             # بدون سرنخ/مشتری
    dup = items(w) + [items(w)[0]]
    assert call(w, "post", "/quotes", json={"customer_id": w.customer.id, "items": dup}).status_code == 422
    assert call(w, "post", "/quotes", json={"customer_id": 9999, "items": items(w)}).status_code == 422
    assert call(w, "post", "/quotes", json={"lead_id": 9999, "items": items(w)}).status_code == 404
    bad = [{"variant_id": w.v1.id, "qty": 0, "unit_price": 100}]
    assert call(w, "post", "/quotes", json={"customer_id": w.customer.id, "items": bad}).status_code == 422
    lead = new_lead(w)
    call(w, "post", f"/leads/{lead['id']}/status", json={"status": "lost"})
    assert call(w, "post", "/quotes", json={"lead_id": lead["id"], "items": items(w)}).status_code == 422


def test_quote_edit_only_in_draft_and_status_flow(w):
    q = call(w, "post", "/quotes", json={"customer_id": w.customer.id, "items": items(w)}).json()
    one = [{"variant_id": w.v1.id, "qty": 2, "unit_price": 3_000_000}]
    r = call(w, "patch", f"/quotes/{q['id']}", json={"items": one})
    assert r.status_code == 200 and r.json()["total"] == 6_000_000 and len(r.json()["items"]) == 1
    upd = audits(w.db, "quote", "quote.update")[0]
    assert len(upd.before["items"]) == 2 and len(upd.after["items"]) == 1
    assert call(w, "post", f"/quotes/{q['id']}/accept").status_code == 409     # قبل از ارسال
    assert call(w, "post", f"/quotes/{q['id']}/send").json()["status"] == "sent"
    assert call(w, "patch", f"/quotes/{q['id']}", json={"items": one}).status_code == 409
    assert call(w, "post", f"/quotes/{q['id']}/send").status_code == 409
    assert call(w, "post", f"/quotes/{q['id']}/reject").json()["status"] == "rejected"
    assert call(w, "post", f"/quotes/{q['id']}/accept").status_code == 409


# ---------- تبدیل به سفارش ----------

def accepted_quote(w, **party):
    q = call(w, "post", "/quotes", json={**party, "items": items(w)}).json()
    call(w, "post", f"/quotes/{q['id']}/send")
    r = call(w, "post", f"/quotes/{q['id']}/accept")
    assert r.json()["status"] == "accepted" and r.json()["actions"] == ["convert"]
    return q["id"]


def test_convert_needs_accepted_quote(w):
    q = call(w, "post", "/quotes", json={"customer_id": w.customer.id, "items": items(w)}).json()
    r = call(w, "post", f"/quotes/{q['id']}/convert", json={"due_date": future()})
    assert r.status_code == 409 and r.json()["code"] == "quote_not_accepted"
    assert w.db.scalar(select(func.count()).select_from(Order)) == 0


def test_convert_customer_quote_creates_draft_order(w):
    qid = accepted_quote(w, customer_id=w.customer.id)
    r = call(w, "post", f"/quotes/{qid}/convert", json={"due_date": future()})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["quote"]["status"] == "converted"
    order = w.db.get(Order, out["order_id"])
    assert order.status == "draft" and order.customer_id == w.customer.id and order.total_price == 20_000_000
    rows = w.db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)).all()
    assert sorted((i.variant_id, i.qty, i.unit_price) for i in rows) == sorted((i["variant_id"], i["qty"], i["unit_price"]) for i in items(w))
    conv = audits(w.db, "quote", "quote.convert")[0]
    assert conv.after["order_id"] == order.id and audits(w.db, "order", "order.create")
    # تبدیل دوباره ممکن نیست و سفارش دوم ساخته نمی‌شود
    assert call(w, "post", f"/quotes/{qid}/convert", json={"due_date": future()}).status_code == 409
    assert w.db.scalar(select(func.count()).select_from(Order)) == 1


def test_convert_lead_quote_requires_customer_and_marks_lead_converted(w):
    lead = new_lead(w)
    qid = accepted_quote(w, lead_id=lead["id"])
    r = call(w, "post", f"/quotes/{qid}/convert", json={"due_date": future()})
    assert r.status_code == 422 and r.json()["code"] == "customer_required"
    r = call(w, "post", f"/quotes/{qid}/convert", json={"due_date": future(), "customer_id": w.customer.id})
    assert r.status_code == 200, r.text
    assert r.json()["quote"]["customer_id"] == w.customer.id
    assert call(w, "get", f"/leads/{lead['id']}").json()["status"] == "converted"
    assert call(w, "post", f"/leads/{lead['id']}/status", json={"status": "following"}).status_code == 409


def test_convert_failure_rolls_back_everything(w):
    qid = accepted_quote(w, customer_id=w.customer.id)
    past = (datetime.now(UTC).date() - timedelta(days=2)).isoformat()
    r = call(w, "post", f"/quotes/{qid}/convert", json={"due_date": past})
    assert r.status_code == 422
    assert w.db.get(Quote, qid).status == "accepted"
    assert w.db.scalar(select(func.count()).select_from(Order)) == 0


def test_convert_requires_order_create_permission(w):
    qid = accepted_quote(w, customer_id=w.customer.id)
    from app.models import Permission, RolePermission
    perm = w.db.scalar(select(Permission).where(Permission.code == "order:create"))
    w.db.query(RolePermission).filter_by(role_id=w.sales.role_id, permission_id=perm.id).delete()
    w.db.flush()
    r = call(w, "post", f"/quotes/{qid}/convert", json={"due_date": future()})
    assert r.status_code == 403
    assert w.db.get(Quote, qid).status == "accepted"


# ---------- کمپین ----------

def test_campaign_draft_approve_send_flow(w):
    r = call(w, "post", "/campaigns", user=w.sales, json={"content": "تخفیف ویژه زمستان"})
    assert r.status_code == 403                                                    # sales مجوز کمپین ندارد
    c = call(w, "post", "/campaigns", user=w.mgr, json={"content": "تخفیف ویژه زمستان"}).json()
    assert c["status"] == "draft" and c["approved_by"] is None
    cid = c["id"]
    assert call(w, "post", f"/campaigns/{cid}/send", user=w.mgr).status_code == 409   # قبل از تأیید
    assert call(w, "patch", f"/campaigns/{cid}", user=w.mgr, json={"content": "تخفیف ویژه"}).json()["content"] == "تخفیف ویژه"
    a = call(w, "post", f"/campaigns/{cid}/approve", user=w.mgr).json()
    assert a["status"] == "approved" and a["approved_by"] == w.mgr.id
    assert call(w, "patch", f"/campaigns/{cid}", user=w.mgr, json={"content": "تغییر بعد از تأیید"}).status_code == 409
    assert call(w, "post", f"/campaigns/{cid}/approve", user=w.mgr).status_code == 409
    assert call(w, "post", f"/campaigns/{cid}/send", user=w.mgr).json()["status"] == "sent"
    assert call(w, "post", f"/campaigns/{cid}/send", user=w.mgr).status_code == 409
    assert [a.action for a in audits(w.db, "campaign")] == [
        "campaign.create", "campaign.update", "campaign.approve", "campaign.send",
    ]
    assert w.db.get(Campaign, cid) is not None  # هیچ حذفی در کار نیست


def test_marketing_permissions_enforced_server_side(w):
    for method, path, body in [
        ("get", "/leads", None), ("post", "/leads", {"contact": "0912000"}), ("get", "/quotes", None),
        ("post", "/quotes", {"customer_id": 1, "items": items(w)}), ("get", "/campaigns", None),
    ]:
        kw = {"json": body} if body else {}
        assert call(w, method, path, user=w.wh, **kw).status_code == 403, path
    c = call(w, "post", "/campaigns", user=w.mgr, json={"content": "متن تبلیغ"}).json()
    q = call(w, "post", "/quotes", user=w.mgr, json={"customer_id": w.customer.id, "items": items(w)}).json()
    assert call(w, "post", f"/campaigns/{c['id']}/approve", user=w.sales).status_code == 403
    assert call(w, "post", f"/campaigns/{c['id']}/send", user=w.sales).status_code == 403
    assert call(w, "post", f"/quotes/{q['id']}/send", user=w.acct).status_code == 403
    assert call(w, "get", "/marketing/analysis", user=w.wh, params={"from": "2026-11-01", "to": "2026-11-30"}).status_code == 403
    assert call(w, "get", "/leads").status_code == 200
    w.client.headers.pop("Authorization", None)
    assert w.client.get(f"{API}/leads").status_code == 401


# ---------- تحلیل فروش ----------

def delivered(w, customer, variant, qty, price, when):
    o = Order(customer_id=customer.id, status="delivered", delivered_at=when, due_date=date(2026, 12, 1), total_price=qty * price)
    w.db.add(o)
    w.db.flush()
    w.db.add(OrderItem(order_id=o.id, variant_id=variant.id, qty=qty, unit_price=price))
    w.db.add(ProductMove(variant_id=variant.id, qty=qty, type="production_in", ref_type="production_run", ref_id=0, created_at=when - timedelta(days=1)))
    w.db.flush()
    w.db.add(ProductMove(variant_id=variant.id, qty=-qty, type="delivery", ref_type="order", ref_id=o.id, created_at=when))
    w.db.flush()
    return o.id


def test_sales_analysis_top_products_repeat_customers_and_funnel(w):
    other = Customer(name="رضا احمدی")
    w.db.add(other)
    w.db.flush()
    nov = lambda d: datetime(2026, 11, d, 12, tzinfo=UTC)  # noqa: E731
    delivered(w, w.customer, w.v1, 10, 1_000_000, nov(5))
    delivered(w, w.customer, w.v2, 4, 500_000, nov(12))
    delivered(w, other, w.v1, 2, 1_000_000, nov(20))
    delivered(w, other, w.v1, 50, 1_000_000, datetime(2026, 10, 1, 12, tzinfo=UTC))   # خارج بازه
    rng = {"from": "2026-11-01", "to": "2026-11-30"}
    r = call(w, "get", "/marketing/analysis", params=rng)
    assert r.status_code == 200, r.text
    a = r.json()
    assert [(p["product_name"], p["qty"], p["amount"]) for p in a["top_products"]] == [("کت", 12, 12_000_000), ("شلوار", 4, 2_000_000)]
    assert a["repeat_customers"] == [{"customer_id": w.customer.id, "customer_name": "علی رضایی", "orders_count": 2, "amount": 12_000_000}]
    assert a["leads_total"] == 0 and a["lead_conversion_rate"] is None

    # سرنخ‌ها در بازهٔ تحلیل ساخته می‌شوند (created_at = اکنون)؛ بازه را شامل امروز می‌گیریم
    today = datetime.now(UTC).date()
    l1, l2, l3 = new_lead(w, "0911", "اینستاگرام"), new_lead(w, "0912", "اینستاگرام"), new_lead(w, "0913", None)
    call(w, "post", f"/leads/{l2['id']}/status", json={"status": "lost"})
    qid = accepted_quote(w, lead_id=l1["id"])
    call(w, "post", f"/quotes/{qid}/convert", json={"due_date": future(), "customer_id": w.customer.id})
    cur = {"from": (today - timedelta(days=1)).isoformat(), "to": (today + timedelta(days=1)).isoformat()}
    f = call(w, "get", "/marketing/analysis", params=cur).json()
    assert f["leads_total"] == 3 and f["lead_conversion_rate"] == round(1 / 3, 4)
    assert {r["key"]: r["count"] for r in f["leads_by_status"]} == {"new": 1, "following": 0, "quoted": 0, "converted": 1, "lost": 1}
    assert [(r["key"], r["count"]) for r in f["leads_by_source"]] == [("اینستاگرام", 2), ("نامشخص", 1)]
    assert l3["status"] == "new"


def test_sales_analysis_is_reproducible_and_validates_range(w):
    delivered(w, w.customer, w.v1, 3, 1_000_000, datetime(2026, 11, 5, 12, tzinfo=UTC))
    rng = {"from": "2026-11-01", "to": "2026-11-30"}
    first = call(w, "get", "/marketing/analysis", params=rng).json()
    delivered(w, w.customer, w.v1, 9, 1_000_000, datetime(2026, 12, 20, 12, tzinfo=UTC))   # بعد از بازه
    assert call(w, "get", "/marketing/analysis", params=rng).json() == first
    assert call(w, "get", "/marketing/analysis", params={"from": "2026-12-01", "to": "2026-11-01"}).status_code == 422
