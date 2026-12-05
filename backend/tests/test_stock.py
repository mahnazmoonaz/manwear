import threading
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import (
    AuditLog, BomItem, Customer, Material, MaterialMove, MaterialReservation, Order, OrderItem, Product,
    ProductMove, ProductVariant, Role, User,
)
from app.services import inventory, planning, seed
from tests.conftest import auth_headers, temp_database

API = "/api/v1"


def future(days=10) -> str:
    return (datetime.now(timezone.utc).date() + timedelta(days=days)).isoformat()


@pytest.fixture
def world(client, make_user, seeded):
    admin = make_user("boss", "admin")
    ah = auth_headers(admin)
    w = SimpleNamespace(
        db=seeded, client=client, admin=admin, ah=ah,
        mgr=make_user("mgr", "manager"), wh=make_user("wh", "warehouse"), sales=make_user("seller", "sales"),
    )
    post = lambda url, body: client.post(f"{API}{url}", headers=ah, json=body).json()  # noqa: E731
    w.fabric = post("/materials", {"name": "پارچه", "unit": "متر", "min_stock": 10})
    w.lining = post("/materials", {"name": "آستر", "unit": "متر", "min_stock": 0})
    w.button = post("/materials", {"name": "دکمه", "unit": "عدد", "min_stock": 0})
    w.customer = post("/customers", {"name": "علی رضایی"})
    w.coat = post("/products", {"name": "کت"})
    w.v1 = post(f"/products/{w.coat['id']}/variants", {"size": "L", "color": "مشکی", "sku": "C-L-B"})
    w.v2 = post(f"/products/{w.coat['id']}/variants", {"size": "M", "color": "مشکی", "sku": "C-M-B"})
    for mat, qty, waste in ((w.fabric, 1.5, 5), (w.lining, 2, 10), (w.button, 6, 0)):
        r = client.post(f"{API}/products/{w.coat['id']}/bom", headers=ah, json={"material_id": mat["id"], "qty_per_unit": qty, "waste_percent": waste})
        assert r.status_code == 201, r.text

    def approved_order(qty1=10, qty2=4):
        items = [{"variant_id": w.v1["id"], "qty": qty1, "unit_price": 1_000_000}]
        if qty2:
            items.append({"variant_id": w.v2["id"], "qty": qty2, "unit_price": 1_000_000})
        o = client.post(f"{API}/orders", headers=auth_headers(w.sales), json={"customer_id": w.customer["id"], "due_date": future(), "items": items}).json()
        client.post(f"{API}/orders/{o['id']}/submit", headers=auth_headers(w.sales))
        r = client.post(f"{API}/orders/{o['id']}/approve", headers=auth_headers(w.mgr))
        assert r.json()["status"] == "approved", r.text
        return o["id"]

    def receive(material, qty, cost=100_000):
        r = client.post(f"{API}/stock/receipt", headers=auth_headers(w.wh), json={"material_id": material["id"], "qty": qty, "unit_cost": cost})
        assert r.status_code == 201, r.text
        return r.json()

    w.approved_order, w.receive = approved_order, receive
    return w


def stock_of(w, material):
    return float(inventory.stock_of(w.db, material["id"]))


def actions(db, entity=None, action=None):
    q = select(AuditLog).order_by(AuditLog.id)
    if entity:
        q = q.where(AuditLog.entity == entity)
    if action:
        q = q.where(AuditLog.action == action)
    return list(db.scalars(q))


# ---------- محاسبه نیاز مواد ----------

def test_material_needs_with_waste(world):
    w = world
    oid = w.approved_order(10, 4)  # ۱۴ کت
    r = w.client.get(f"{API}/orders/{oid}/material-needs", headers=w.ah)
    assert r.status_code == 200
    lines = {l["material_name"]: l for l in r.json()["lines"]}
    assert lines["پارچه"]["required"] == pytest.approx(14 * 1.5 * 1.05)   # ۲۲٫۰۵
    assert lines["آستر"]["required"] == pytest.approx(14 * 2 * 1.10)      # ۳۰٫۸
    assert lines["دکمه"]["required"] == 84
    assert all(l["shortfall"] == l["required"] for l in lines.values())    # انبار خالی
    assert r.json()["sufficient"] is False and r.json()["has_reservation"] is False


def test_needs_rounds_up_to_three_decimals_and_sums_per_material(world):
    w = world
    p = w.client.post(f"{API}/products", headers=w.ah, json={"name": "شلوار"}).json()
    v = w.client.post(f"{API}/products/{p['id']}/variants", headers=w.ah, json={"size": "L", "color": "سرمه‌ای", "sku": "P-L-N"}).json()
    w.client.post(f"{API}/products/{p['id']}/bom", headers=w.ah, json={"material_id": w.fabric["id"], "qty_per_unit": 0.3333, "waste_percent": 7})
    o = w.client.post(f"{API}/orders", headers=auth_headers(w.sales), json={"customer_id": w.customer["id"], "due_date": future(), "items": [{"variant_id": v["id"], "qty": 3, "unit_price": 10}]}).json()
    need = planning.required_by_material(w.db, o["id"])
    # ۳ × ۰٫۳۳۳۳ × ۱٫۰۷ = ۱٫۰۶۹۸۹۳ → گرد به بالا ۱٫۰۷۰
    assert need == {w.fabric["id"]: Decimal("1.070")}


def test_needs_error_when_product_has_no_bom(world):
    w = world
    p = w.client.post(f"{API}/products", headers=w.ah, json={"name": "بدون BOM"}).json()
    v = w.client.post(f"{API}/products/{p['id']}/variants", headers=w.ah, json={"size": "L", "color": "قرمز", "sku": "X-1"}).json()
    o = w.client.post(f"{API}/orders", headers=auth_headers(w.sales), json={"customer_id": w.customer["id"], "due_date": future(), "items": [{"variant_id": v["id"], "qty": 1, "unit_price": 10}]}).json()
    r = w.client.get(f"{API}/orders/{o['id']}/material-needs", headers=w.ah)
    assert r.status_code == 422 and r.json()["code"] == "bom_missing" and "بدون BOM" in r.json()["message"]


# ---------- رسید، دفتر حرکات، موجودی منفی ----------

def test_receipt_creates_ledger_move_and_audit(world):
    w = world
    move = w.receive(w.fabric, 40.5, 120_000)
    assert move["type"] == "receipt" and move["qty"] == 40.5 and move["balance_after"] == 40.5 and move["unit_cost"] == 120_000
    row = actions(w.db, "material_move", "stock.receipt")[0]
    assert row.user_id == w.wh.id and row.before is None and row.after["stock_before"] == "0" and row.after["stock_after"] == "40.5"
    w.receive(w.fabric, 9.5)
    assert stock_of(w, w.fabric) == 50
    assert w.db.scalar(select(func.count()).select_from(MaterialMove).where(MaterialMove.material_id == w.fabric["id"])) == 2


def test_receipt_validation(world):
    w = world
    h = auth_headers(w.wh)
    bad = [
        {"material_id": w.fabric["id"], "qty": 0, "unit_cost": 100},
        {"material_id": w.fabric["id"], "qty": -3, "unit_cost": 100},
        {"material_id": w.fabric["id"], "qty": 1, "unit_cost": 0},
        {"material_id": w.fabric["id"], "qty": 1.2345, "unit_cost": 100},
        {"material_id": w.fabric["id"], "qty": 1},
        {"qty": 1, "unit_cost": 100},
    ]
    for b in bad:
        assert w.client.post(f"{API}/stock/receipt", headers=h, json=b).status_code == 422, b
    assert w.client.post(f"{API}/stock/receipt", headers=h, json={"material_id": 999999, "qty": 1, "unit_cost": 5}).json()["code"] == "material_not_found"
    w.client.delete(f"{API}/materials/{w.button['id']}", headers=w.ah)
    assert w.client.post(f"{API}/stock/receipt", headers=h, json={"material_id": w.button["id"], "qty": 1, "unit_cost": 5}).json()["code"] == "material_inactive"
    assert w.db.scalar(select(func.count()).select_from(MaterialMove)) == 0


def test_stock_can_never_go_negative(world):
    w = world
    w.receive(w.fabric, 5)
    n = w.db.scalar(select(func.count()).select_from(MaterialMove))
    # تعدیل منفی بیشتر از موجودی
    r = w.client.post(f"{API}/stock/adjust", headers=auth_headers(w.mgr), json={"material_id": w.fabric["id"], "qty": -5.001, "reason": "شمارش مجدد"})
    assert r.status_code == 409 and r.json()["code"] == "negative_stock"
    # حواله بیشتر از موجودی
    oid = w.approved_order(1, 0)
    w.client.post(f"{API}/orders/{oid}/material-needs", headers=auth_headers(w.mgr))
    r = w.client.post(f"{API}/stock/issue", headers=auth_headers(w.wh), json={"order_id": oid, "items": [{"material_id": w.fabric["id"], "qty": 5.001}]})
    assert r.status_code == 409 and r.json()["code"] == "insufficient_stock"
    assert w.db.scalar(select(func.count()).select_from(MaterialMove)) == n
    assert stock_of(w, w.fabric) == 5


def test_database_blocks_negative_stock_and_edits_even_if_service_is_bypassed(world):
    w = world
    w.receive(w.fabric, 5)
    mid = w.fabric["id"]
    with pytest.raises(DBAPIError):
        with w.db.begin_nested():
            w.db.add(MaterialMove(material_id=mid, qty=Decimal("-5.001"), type="adjust"))
            w.db.flush()
    move_id = w.db.scalar(select(MaterialMove.id).where(MaterialMove.material_id == mid))
    for sql in ("UPDATE material_moves SET qty = 9 WHERE id = :i", "DELETE FROM material_moves WHERE id = :i"):
        with pytest.raises(DBAPIError):
            with w.db.begin_nested():
                w.db.execute(text(sql), {"i": move_id})
    assert stock_of(w, w.fabric) == 5
    # محصول نهایی هم همین قاعده را دارد
    with pytest.raises(DBAPIError):
        with w.db.begin_nested():
            w.db.add(ProductMove(variant_id=w.v1["id"], qty=-1, type="adjust"))
            w.db.flush()


def test_adjust_is_sensitive_and_audited(world):
    w = world
    w.receive(w.fabric, 10)
    body = {"material_id": w.fabric["id"], "qty": -2.5, "reason": "ضایعات انبار"}
    for user in (w.wh, w.sales):
        assert w.client.post(f"{API}/stock/adjust", headers=auth_headers(user), json=body).status_code == 403
    assert stock_of(w, w.fabric) == 10
    r = w.client.post(f"{API}/stock/adjust", headers=auth_headers(w.mgr), json=body)
    assert r.status_code == 201 and r.json()["type"] == "adjust" and r.json()["qty"] == -2.5 and r.json()["balance_after"] == 7.5
    row = actions(w.db, "material_move", "stock.adjust")[0]
    assert row.user_id == w.mgr.id and row.after["reason"] == "ضایعات انبار" and row.after["stock_after"] == "7.5"
    for bad in ({**body, "reason": ""}, {**body, "reason": "x"}, {**body, "qty": 0}, {k: v for k, v in body.items() if k != "reason"}):
        assert w.client.post(f"{API}/stock/adjust", headers=auth_headers(w.mgr), json=bad).status_code == 422
    assert stock_of(w, w.fabric) == 7.5


# ---------- رزرو ----------

def test_second_order_sees_reservation_of_first(world):
    w = world
    w.receive(w.fabric, 30)
    w.receive(w.lining, 100)
    w.receive(w.button, 500)
    a, b = w.approved_order(10, 4), w.approved_order(10, 4)   # هرکدام ۲۲٫۰۵ متر پارچه
    mh = auth_headers(w.mgr)

    ra = w.client.post(f"{API}/orders/{a}/material-needs", headers=mh).json()
    assert ra["sufficient"] is True and ra["has_reservation"] is True and ra["status"] == "materials_check"
    res = w.db.scalar(select(MaterialReservation.qty).where(MaterialReservation.order_id == a, MaterialReservation.material_id == w.fabric["id"]))
    assert res == Decimal("22.050")

    rb = w.client.post(f"{API}/orders/{b}/material-needs", headers=mh).json()
    fabric_b = next(l for l in rb["lines"] if l["material_name"] == "پارچه")
    assert rb["sufficient"] is False and rb["status"] == "waiting_purchase" and rb["has_reservation"] is False
    assert fabric_b["stock"] == 30 and fabric_b["reserved_by_others"] == pytest.approx(22.05)
    assert fabric_b["available"] == pytest.approx(7.95) and fabric_b["shortfall"] == pytest.approx(14.1)
    # سفارش دوم چیزی رزرو نکرده (همه یا هیچ)
    assert w.db.scalar(select(func.count()).select_from(MaterialReservation).where(MaterialReservation.order_id == b, MaterialReservation.qty > 0)) == 0

    stock = {r["name"]: r for r in w.client.get(f"{API}/stock", headers=mh).json()["items"]}
    assert stock["پارچه"]["stock"] == 30 and stock["پارچه"]["reserved"] == pytest.approx(22.05) and stock["پارچه"]["available"] == pytest.approx(7.95)

    # لغو سفارش اول رزرو را آزاد می‌کند؛ سفارش دوم حالا کافی است
    assert w.client.post(f"{API}/orders/{a}/cancel", headers=mh, json={"reason": "انصراف"}).status_code == 200
    rb2 = w.client.post(f"{API}/orders/{b}/material-needs", headers=mh).json()
    assert rb2["sufficient"] is True and rb2["has_reservation"] is True and rb2["status"] == "waiting_purchase"
    audit = actions(w.db, "order", "order.material_check")
    assert [r.after["sufficient"] for r in audit] == [True, False, True]
    assert audit[1].before["status"] == "approved" and audit[1].after["status"] == "waiting_purchase"


def test_check_materials_rules(world):
    w = world
    oid = w.approved_order(1, 0)
    mh = auth_headers(w.mgr)
    # فقط مدیر/ادمین مجوز order:allocate دارند
    assert w.client.post(f"{API}/orders/{oid}/material-needs", headers=auth_headers(w.wh)).status_code == 403
    assert w.client.post(f"{API}/orders/{oid}/material-needs", headers=auth_headers(w.sales)).status_code == 403
    assert w.client.get(f"{API}/orders/{oid}/material-needs", headers=auth_headers(w.sales)).status_code == 403
    # پیش‌نمایش (GET) هیچ تغییری نمی‌دهد
    assert w.client.get(f"{API}/orders/{oid}/material-needs", headers=mh).status_code == 200
    assert w.db.get(Order, oid).status == "approved" and actions(w.db, "order", "order.material_check") == []
    # سفارش پیش‌نویس/لغوشده قابل بررسی نیست
    draft = w.client.post(f"{API}/orders", headers=auth_headers(w.sales), json={"customer_id": w.customer["id"], "due_date": future(), "items": [{"variant_id": w.v1["id"], "qty": 1, "unit_price": 5}]}).json()
    r = w.client.post(f"{API}/orders/{draft['id']}/material-needs", headers=mh)
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"


# ---------- حواله ----------

def test_allocate_issues_materials_and_moves_order(world):
    w = world
    w.receive(w.fabric, 30)
    w.receive(w.lining, 100)
    w.receive(w.button, 500)
    oid = w.approved_order(10, 4)
    mh, wh = auth_headers(w.mgr), auth_headers(w.wh)

    # قبل از بررسی مواد حواله ممکن نیست
    r = w.client.post(f"{API}/orders/{oid}/allocate", headers=wh)
    assert r.status_code == 409 and r.json()["code"] == "materials_not_checked"
    w.client.post(f"{API}/orders/{oid}/material-needs", headers=mh)
    assert w.client.post(f"{API}/orders/{oid}/allocate", headers=auth_headers(w.sales)).status_code == 403

    r = w.client.post(f"{API}/orders/{oid}/allocate", headers=wh)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "materials_allocated"
    assert stock_of(w, w.fabric) == pytest.approx(30 - 22.05)
    assert stock_of(w, w.lining) == pytest.approx(100 - 30.8) and stock_of(w, w.button) == 500 - 84
    issues = list(w.db.scalars(select(MaterialMove).where(MaterialMove.type == "issue")))
    assert len(issues) == 3 and all(m.ref_type == "order" and m.ref_id == oid and m.qty < 0 for m in issues)
    assert w.db.scalar(select(func.sum(MaterialReservation.qty)).where(MaterialReservation.order_id == oid)) == 0
    # ممیزی: یک ردیف برای سفارش و یک ردیف برای هر حرکت
    row = actions(w.db, "order", "order.allocate")[0]
    assert row.user_id == w.wh.id and row.before["status"] == "materials_check" and row.after["status"] == "materials_allocated" and len(row.after["issued"]) == 3
    assert len(actions(w.db, "material_move", "stock.issue")) == 3
    # حواله دوباره رد می‌شود و چیزی ثبت نمی‌کند
    assert w.client.post(f"{API}/orders/{oid}/allocate", headers=wh).status_code == 409
    assert w.db.scalar(select(func.count()).select_from(MaterialMove).where(MaterialMove.type == "issue")) == 3
    # نیاز مواد بعد از حواله: مصرف‌شده = نیاز، چیزی باقی نمانده
    lines = w.client.get(f"{API}/orders/{oid}/material-needs", headers=mh).json()["lines"]
    assert all(l["remaining"] == 0 and l["issued"] == pytest.approx(l["required"]) and l["shortfall"] == 0 for l in lines)


def test_allocate_rejects_more_than_stock_and_writes_nothing(world):
    w = world
    w.receive(w.fabric, 30)
    w.receive(w.lining, 10)        # آستر کم است (نیاز ۳۰٫۸)
    w.receive(w.button, 500)
    oid = w.approved_order(10, 4)
    w.client.post(f"{API}/orders/{oid}/material-needs", headers=auth_headers(w.mgr))
    assert w.db.get(Order, oid).status == "waiting_purchase"
    n_moves = w.db.scalar(select(func.count()).select_from(MaterialMove))
    r = w.client.post(f"{API}/orders/{oid}/allocate", headers=auth_headers(w.wh))
    assert r.status_code == 409 and r.json()["code"] == "insufficient_stock" and "آستر" in r.json()["message"]
    assert w.db.get(Order, oid).status == "waiting_purchase"
    assert w.db.scalar(select(func.count()).select_from(MaterialMove)) == n_moves
    assert stock_of(w, w.fabric) == 30 and stock_of(w, w.button) == 500
    # بعد از رسید کالا: بررسی دوباره و حواله از waiting_purchase به materials_allocated
    w.receive(w.lining, 25)
    r = w.client.post(f"{API}/orders/{oid}/material-needs", headers=auth_headers(w.mgr)).json()
    assert r["sufficient"] is True
    assert w.client.post(f"{API}/orders/{oid}/allocate", headers=auth_headers(w.wh)).json()["status"] == "materials_allocated"


def test_manual_issue_respects_other_orders_reservations(world):
    w = world
    w.receive(w.fabric, 30)
    w.receive(w.lining, 100)
    w.receive(w.button, 500)
    a, b = w.approved_order(10, 4), w.approved_order(1, 0)
    mh, wh = auth_headers(w.mgr), auth_headers(w.wh)
    w.client.post(f"{API}/orders/{a}/material-needs", headers=mh)     # ۲۲٫۰۵ از ۳۰ رزرو
    w.client.post(f"{API}/orders/{b}/material-needs", headers=mh)     # سفارش b: ۱٫۵۷۵ → ۲۴ ... کافی است
    # سفارش b فقط تا سقف موجودی بدون رزرو دیگران می‌تواند بردارد
    r = w.client.post(f"{API}/stock/issue", headers=wh, json={"order_id": b, "items": [{"material_id": w.fabric["id"], "qty": 9}]})
    assert r.status_code == 409 and r.json()["code"] == "insufficient_stock"
    ok = w.client.post(f"{API}/stock/issue", headers=wh, json={"order_id": b, "items": [{"material_id": w.fabric["id"], "qty": 1.575}]})
    assert ok.status_code == 201 and ok.json()[0]["type"] == "issue" and ok.json()[0]["qty"] == -1.575
    res = w.db.scalar(select(MaterialReservation.qty).where(MaterialReservation.order_id == b, MaterialReservation.material_id == w.fabric["id"]))
    assert res == 0  # رزرو b به همان اندازه مصرف شد
    # قواعد دیگر
    dup = {"order_id": b, "items": [{"material_id": w.fabric["id"], "qty": 1}, {"material_id": w.fabric["id"], "qty": 1}]}
    assert w.client.post(f"{API}/stock/issue", headers=wh, json=dup).status_code == 422
    assert w.client.post(f"{API}/stock/issue", headers=wh, json={"order_id": b, "items": []}).status_code == 422
    assert w.client.post(f"{API}/stock/issue", headers=auth_headers(w.sales), json={"order_id": b, "items": [{"material_id": w.fabric["id"], "qty": 1}]}).status_code == 403
    fresh = w.approved_order(1, 0)   # هنوز approved: حواله مجاز نیست
    r = w.client.post(f"{API}/stock/issue", headers=wh, json={"order_id": fresh, "items": [{"material_id": w.fabric["id"], "qty": 1}]})
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"


def test_cancel_after_allocation_returns_materials_to_stock(world):
    w = world
    w.receive(w.fabric, 30)
    w.receive(w.lining, 100)
    w.receive(w.button, 500)
    oid = w.approved_order(10, 4)
    w.client.post(f"{API}/orders/{oid}/material-needs", headers=auth_headers(w.mgr))
    w.client.post(f"{API}/orders/{oid}/allocate", headers=auth_headers(w.wh))
    assert stock_of(w, w.fabric) == pytest.approx(7.95)
    r = w.client.post(f"{API}/orders/{oid}/cancel", headers=auth_headers(w.mgr), json={"reason": "انصراف مشتری"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert stock_of(w, w.fabric) == 30 and stock_of(w, w.lining) == 100 and stock_of(w, w.button) == 500
    returns = list(w.db.scalars(select(MaterialMove).where(MaterialMove.type == "return")))
    assert len(returns) == 3 and all(m.ref_id == oid and m.qty > 0 for m in returns)
    row = actions(w.db, "order", "order.cancel")[0]
    assert len(row.after["stock"]["returned"]) == 3
    assert inventory.issued_to_order(w.db, oid) == {k: Decimal(0) for k in (w.fabric["id"], w.lining["id"], w.button["id"])}


# ---------- هشدار حداقل موجودی و حرکات ----------

def test_min_stock_alerts(world):
    w = world
    ah = w.ah
    names = lambda: [r["name"] for r in w.client.get(f"{API}/stock/alerts", headers=ah).json()["items"]]  # noqa: E731
    assert names() == ["پارچه"]              # min_stock=10 و موجودی ۰
    w.receive(w.fabric, 9.999)
    assert names() == ["پارچه"]
    w.receive(w.fabric, 0.001)               # دقیقاً برابر حداقل: هشدار نیست (فقط «کمتر از»)
    assert names() == []
    w.client.post(f"{API}/stock/adjust", headers=ah, json={"material_id": w.fabric["id"], "qty": -1, "reason": "تست هشدار"})
    assert names() == ["پارچه"]
    w.client.delete(f"{API}/materials/{w.fabric['id']}", headers=ah)
    assert names() == []                     # مادهٔ غیرفعال هشدار نمی‌دهد
    row = w.client.get(f"{API}/stock", headers=ah, params={"below_min": "true", "is_active": "false"}).json()["items"][0]
    assert row["below_min"] is True and row["stock"] == 9


def test_material_moves_history_with_running_balance(world):
    w = world
    w.receive(w.fabric, 10)
    w.receive(w.fabric, 5)
    w.client.post(f"{API}/stock/adjust", headers=w.ah, json={"material_id": w.fabric["id"], "qty": -3, "reason": "افت"})
    r = w.client.get(f"{API}/materials/{w.fabric['id']}/moves", headers=auth_headers(w.wh)).json()
    assert r["total"] == 3
    assert [(m["type"], m["qty"], m["balance_after"]) for m in r["items"]] == [("adjust", -3, 12), ("receipt", 5, 15), ("receipt", 10, 10)]
    assert r["items"][0]["created_by_name"] == "boss"
    p2 = w.client.get(f"{API}/materials/{w.fabric['id']}/moves", headers=w.ah, params={"limit": 1, "offset": 2}).json()
    assert [m["balance_after"] for m in p2["items"]] == [10]
    assert w.client.get(f"{API}/materials/999999/moves", headers=w.ah).status_code == 404
    assert w.client.get(f"{API}/materials/{w.fabric['id']}/moves", headers=auth_headers(w.sales)).status_code == 403


def test_stock_permissions(world):
    w = world
    for user, expected in ((w.wh, 200), (w.mgr, 200), (w.sales, 403)):
        assert w.client.get(f"{API}/stock", headers=auth_headers(user)).status_code == expected
    assert w.client.post(f"{API}/stock/receipt", headers=auth_headers(w.sales), json={"material_id": w.fabric["id"], "qty": 1, "unit_cost": 5}).status_code == 403
    assert w.db.scalar(select(func.count()).select_from(MaterialMove)) == 0


def test_product_ledger_rejects_negative(world):
    w = world
    actor = w.wh
    vid = w.v1["id"]
    inventory.record_product_move(w.db, actor, None, vid, 10, "production_in", ref_type="run", ref_id=1)
    assert inventory.product_stock(w.db, vid) == 10
    with pytest.raises(AppError) as exc:
        inventory.record_product_move(w.db, actor, None, vid, -11, "delivery")
    assert exc.value.code == "insufficient_stock"
    inventory.record_product_move(w.db, actor, None, vid, -10, "delivery")
    assert inventory.product_stock(w.db, vid) == 0
    assert len(actions(w.db, "product_move")) == 2


# ---------- هم‌زمانی واقعی (دو اتصال جدا به دیتابیس) ----------

def _concurrent(db_url, fn_a, fn_b):
    engine = create_engine(db_url)
    barrier = threading.Barrier(2)
    results = [None, None]

    def run(i, fn):
        with Session(engine) as db:
            barrier.wait()
            try:
                results[i] = fn(db)
            except AppError as exc:
                results[i] = exc

    threads = [threading.Thread(target=run, args=(i, fn)) for i, fn in enumerate((fn_a, fn_b))]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    engine.dispose()
    return results


def _setup_competition(db_url):
    """دو سفارش تأییدشده که هرکدام ۲۰ متر پارچه لازم دارند و فقط ۳۰ متر موجود است."""
    engine = create_engine(db_url)
    with Session(engine) as db:
        seed.run_seed(db)
        role = db.scalar(select(Role).where(Role.name == "manager"))
        user = User(username="m", password_hash="x", full_name="m", role_id=role.id)
        customer = Customer(name="c")
        fabric = Material(name="پارچه", unit="متر", min_stock=0)
        product = Product(name="کت")
        db.add_all([user, customer, fabric, product])
        db.flush()
        variant = ProductVariant(product_id=product.id, size="L", color="x", sku="K1")
        db.add_all([variant, BomItem(product_id=product.id, material_id=fabric.id, qty_per_unit=Decimal("2"), waste_percent=Decimal("0"))])
        db.flush()
        orders = []
        for _ in range(2):
            o = Order(customer_id=customer.id, status="approved", due_date=datetime.now(timezone.utc).date() + timedelta(days=5))
            db.add(o)
            db.flush()
            db.add(OrderItem(order_id=o.id, variant_id=variant.id, qty=10, unit_price=100))
            orders.append(o.id)
        db.add(MaterialMove(material_id=fabric.id, qty=Decimal("30"), type="receipt", unit_cost=10))
        db.commit()
        ids = (user.id, fabric.id, orders)
    engine.dispose()
    return ids


def test_two_concurrent_checks_cannot_both_reserve_the_same_stock():
    with temp_database() as url:
        for _ in range(3):  # چند بار تکرار؛ قفل ردیف باید هر بار نتیجه را قطعی کند
            user_id, fabric_id, orders = _setup_competition(url) if _ == 0 else (user_id, fabric_id, orders)
            if _ > 0:
                # هر دور دو سفارش تازه
                engine = create_engine(url)
                with Session(engine) as db:
                    db.execute(text("DELETE FROM material_reservations"))
                    db.execute(text("UPDATE orders SET status='approved'"))
                    db.commit()
                engine.dispose()
            actor = SimpleNamespace(id=user_id)
            res = _concurrent(
                url,
                lambda db: planning.check_materials(db, actor, None, orders[0]),
                lambda db: planning.check_materials(db, actor, None, orders[1]),
            )
            assert all(isinstance(r, dict) for r in res), res
            assert sorted(r["sufficient"] for r in res) == [False, True]
        engine = create_engine(url)
        with Session(engine) as db:
            reserved = db.scalar(select(func.coalesce(func.sum(MaterialReservation.qty), 0)))
            assert reserved <= inventory.stock_of(db, fabric_id)
        engine.dispose()


def test_two_concurrent_issues_cannot_overdraw_stock():
    with temp_database() as url:
        user_id, fabric_id, orders = _setup_competition(url)
        engine = create_engine(url)
        with Session(engine) as db:   # هر دو سفارش در وضعیتی که حواله مجاز است
            db.execute(text("UPDATE orders SET status='materials_check'"))
            db.commit()
        engine.dispose()
        actor = SimpleNamespace(id=user_id)
        res = _concurrent(
            url,
            lambda db: planning.issue_materials(db, actor, None, orders[0], [{"material_id": fabric_id, "qty": Decimal("20")}]),
            lambda db: planning.issue_materials(db, actor, None, orders[1], [{"material_id": fabric_id, "qty": Decimal("20")}]),
        )
        assert sum(isinstance(r, list) for r in res) == 1 and sum(isinstance(r, AppError) for r in res) == 1, res
        engine = create_engine(url)
        with Session(engine) as db:
            assert inventory.stock_of(db, fabric_id) == Decimal("10")
        engine.dispose()
