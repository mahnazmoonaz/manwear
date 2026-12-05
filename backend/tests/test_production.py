from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import (
    Customer, Order, OrderItem, Product, ProductionDisposition, ProductionLog, ProductionRun, ProductMove,
    ProductVariant, QualityCheck, Role, User,
)
from app.models.production import RUN_STATUSES
from app.services import inventory, production, seed
from tests.conftest import auth_headers, temp_database
from tests.test_stock import _concurrent, actions, world  # noqa: F401

API = "/api/v1"
STEPS = ["cutting", "sewing", "ironing", "packaging"]


@pytest.fixture
def shop(world, make_user):
    w = world
    w.prod = make_user("workshop", "production")
    w.qa = make_user("inspector", "quality")
    for m, qty in ((w.fabric, 1000), (w.lining, 1000), (w.button, 10000)):
        w.receive(m, qty)

    def allocated_order(q1=10, q2=4):
        oid = w.approved_order(q1, q2)
        assert w.client.post(f"{API}/orders/{oid}/material-needs", headers=auth_headers(w.mgr)).json()["sufficient"] is True
        r = w.client.post(f"{API}/orders/{oid}/allocate", headers=auth_headers(w.wh))
        assert r.json()["status"] == "materials_allocated", r.text
        return oid

    def start(oid=None):
        oid = oid or allocated_order()
        r = w.client.post(f"{API}/runs", headers=auth_headers(w.prod), json={"order_id": oid})
        assert r.status_code == 201, r.text
        return oid, r.json()

    def log(run_id, step, good=0, defective=0, scrap=0, user=None):
        return w.client.post(f"{API}/runs/{run_id}/log", headers=auth_headers(user or w.prod),
                             json={"step_code": step, "good": good, "defective": defective, "scrap": scrap})

    def qc(run_id, result, reason=None, defective_qty=0, user=None):
        body = {"result": result, "defective_qty": defective_qty}
        if reason:
            body["reason"] = reason
        return w.client.post(f"{API}/runs/{run_id}/qc", headers=auth_headers(user or w.qa), json=body)

    def decide(run_id, decision, step=None, user=None):
        body = {"decision": decision}
        if step:
            body["step_code"] = step
        return w.client.post(f"{API}/runs/{run_id}/decision", headers=auth_headers(user or w.mgr), json=body)

    def run(run_id):
        return w.client.get(f"{API}/runs/{run_id}", headers=auth_headers(w.mgr)).json()

    def order_status(oid):
        return w.db.get(Order, oid).status

    def finish_production(run_id, good=14):
        for step in STEPS:
            assert log(run_id, step, good=good).status_code == 200

    w.allocated_order, w.start, w.log, w.qc, w.decide, w.run, w.order_status, w.finish = (
        allocated_order, start, log, qc, decide, run, order_status, finish_production)
    return w


def stage(run, code):
    return next(s for s in run["stages"] if s["code"] == code)


def product_stock(w):
    return {v["sku"]: inventory.product_stock(w.db, v["id"]) for v in (w.v1, w.v2)}


# ---------- شروع تولید ----------

def test_start_production_moves_order_and_rejects_wrong_states(shop):
    w = shop
    oid = w.approved_order(10, 4)       # هنوز approved
    r = w.client.post(f"{API}/runs", headers=auth_headers(w.prod), json={"order_id": oid})
    assert r.status_code == 409 and r.json()["code"] == "order_not_ready_for_production"
    assert w.db.scalar(select(func.count()).select_from(ProductionRun)) == 0

    oid, run = w.start()
    assert run["status"] == "in_progress" and run["ordered_qty"] == 14 and w.order_status(oid) == "in_production"
    assert [s["code"] for s in run["stages"]] == STEPS + ["qc"]
    assert stage(run, "cutting")["input"] == 14 and stage(run, "sewing")["input"] == 0
    assert run["actions"] == ["log"]                  # کاربر تولید می‌تواند نتیجه ثبت کند
    row = actions(w.db, "production_run", "production_run.create")[0]
    assert row.user_id == w.prod.id and row.before is None and row.after["status"] == "in_progress"
    assert actions(w.db, "order", "order.start_production")[0].after["status"] == "in_production"
    # دوباره شروع
    r = w.client.post(f"{API}/runs", headers=auth_headers(w.prod), json={"order_id": oid})
    assert r.status_code == 409 and r.json()["code"] in ("order_not_ready_for_production", "run_exists")
    assert w.client.post(f"{API}/runs", headers=auth_headers(w.prod), json={"order_id": 999999}).status_code == 404


# ---------- ثبت نتیجه: مجموع نباید از ورودی بیشتر شود ----------

def test_sum_cannot_exceed_stage_input(shop):
    w = shop
    oid, run = w.start()
    rid = run["id"]
    # ورودی مرحلهٔ دوم هنوز صفر است: ترتیب مراحل رعایت می‌شود
    r = w.log(rid, "sewing", good=1)
    assert r.status_code == 422 and r.json()["code"] == "exceeds_input"
    n_logs = w.db.scalar(select(func.count()).select_from(ProductionLog))
    for kw in ({"good": 15}, {"good": 10, "defective": 3, "scrap": 2}, {"defective": 15}, {"scrap": 15}):
        r = w.log(rid, "cutting", **kw)
        assert r.status_code == 422 and r.json()["code"] == "exceeds_input", kw
    assert "۱۴" not in r.json()["message"] and "14" in r.json()["message"]
    assert w.db.scalar(select(func.count()).select_from(ProductionLog)) == n_logs

    # تجمعی: ۱۲ ثبت شد؛ ۳ دیگر جا ندارد، ۲ دقیقاً جا دارد
    assert w.log(rid, "cutting", good=10, defective=1, scrap=1).status_code == 200
    assert w.log(rid, "cutting", good=3).json()["code"] == "exceeds_input"
    r = w.log(rid, "cutting", good=2)
    assert r.status_code == 200
    cut = stage(r.json(), "cutting")
    assert (cut["good"], cut["defective"], cut["scrap"], cut["wip"]) == (12, 1, 1, 0)
    assert stage(r.json(), "sewing")["input"] == 12          # ورودی مرحلهٔ بعد = سالمِ قبلی
    assert w.log(rid, "cutting", good=1).status_code == 422  # مرحله کامل است
    assert w.log(rid, "sewing", good=13).status_code == 422
    assert w.log(rid, "sewing", good=12).status_code == 200


def test_log_input_validation(shop):
    w = shop
    _, run = w.start()
    rid = run["id"]
    n = w.db.scalar(select(func.count()).select_from(ProductionLog))
    assert w.log(rid, "cutting").json()["code"] == "empty_result"
    for bad in ({"step_code": "qc", "good": 1}, {"step_code": "x", "good": 1}, {"step_code": "cutting", "good": -1},
                {"step_code": "cutting", "good": 1.5}, {"good": 1}, {"step_code": "cutting", "good": 1, "bogus": 1}):
        assert w.client.post(f"{API}/runs/{rid}/log", headers=auth_headers(w.prod), json=bad).status_code == 422, bad
    assert w.db.scalar(select(func.count()).select_from(ProductionLog)) == n
    assert w.client.post(f"{API}/runs/999999/log", headers=auth_headers(w.prod), json={"step_code": "cutting", "good": 1}).status_code == 404


def test_waste_rate_per_stage_and_overall(shop):
    w = shop
    _, run = w.start()
    rid = run["id"]
    w.log(rid, "cutting", good=12, defective=1, scrap=1)            # (۱+۱)/۱۴
    w.log(rid, "sewing", good=9, defective=2, scrap=1)               # ورودی ۱۲ → (۲+۱)/۱۲
    r = w.run(rid)
    assert stage(r, "cutting")["waste_rate"] == pytest.approx(2 / 14, abs=1e-4)
    assert stage(r, "sewing")["waste_rate"] == pytest.approx(3 / 12, abs=1e-4)
    assert stage(r, "ironing")["waste_rate"] == 0 and stage(r, "ironing")["input"] == 9
    assert stage(r, "packaging")["waste_rate"] is None                # هنوز ورودی ندارد
    assert r["waste_rate"] == pytest.approx((2 + 3) / (14 + 12 + 9 + 0), abs=1e-4)
    assert r["outstanding_defects"] == 3
    row = actions(w.db, "production_log", "production.log")[0]
    assert row.user_id == w.prod.id and row.after["step_code"] == "cutting" and row.after["good_qty"] == 12


# ---------- مسیر کامل و کنترل کیفیت ----------

def test_happy_path_to_ready_creates_finished_goods(shop):
    w = shop
    oid, run = w.start()
    rid = run["id"]
    for step in STEPS[:-1]:
        assert w.log(rid, step, good=14).status_code == 200
        assert w.run(rid)["status"] == "in_progress"
    r = w.log(rid, "packaging", good=14)
    assert r.json()["status"] == "qc" and w.order_status(oid) == "qc"           # همهٔ قطعات حساب شد ⇒ کنترل کیفیت
    assert r.json()["actions"] == []                                            # کاربر تولید در qc کاری ندارد
    assert w.client.get(f"{API}/runs/{rid}", headers=auth_headers(w.qa)).json()["actions"] == ["qc"]

    assert w.log(rid, "cutting", good=1).json()["code"] == "run_not_open"       # در qc دیگر ثبت تولید ممکن نیست
    r = w.qc(rid, "pass")
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "completed" and done["final_good"] == 14 and w.order_status(oid) == "ready"
    assert product_stock(w) == {"C-L-B": 10, "C-M-B": 4}                         # production_in به ترتیب اقلام
    moves = list(w.db.scalars(select(ProductMove).where(ProductMove.ref_type == "production_run")))
    assert len(moves) == 2 and all(m.type == "production_in" and m.ref_id == rid for m in moves)
    assert w.db.scalar(select(QualityCheck.result).where(QualityCheck.run_id == rid)) == "pass"
    assert [a.action for a in actions(w.db, "order") if a.action.startswith("order.") and a.action in ("order.start_production", "order.to_qc", "order.ready")] == ["order.start_production", "order.to_qc", "order.ready"]
    assert actions(w.db, "order", "order.ready")[0].after["final_good"] == 14
    assert w.qc(rid, "pass").json()["code"] == "run_not_in_qc"                   # بعد از تکمیل


def test_qc_pass_blocked_while_defects_unresolved_and_fail_needs_reason(shop):
    w = shop
    oid, run = w.start()
    rid = run["id"]
    w.log(rid, "cutting", good=12, defective=2)
    for step in STEPS[1:]:
        w.log(rid, step, good=12)
    assert w.order_status(oid) == "qc" and w.run(rid)["outstanding_defects"] == 2
    r = w.qc(rid, "pass")
    assert r.status_code == 409 and r.json()["code"] == "unresolved_defects"
    # رد بدون علت
    assert w.qc(rid, "fail").status_code == 422
    assert w.client.post(f"{API}/runs/{rid}/qc", headers=auth_headers(w.qa), json={"result": "fail", "reason": "ab"}).status_code == 422
    assert w.client.post(f"{API}/runs/{rid}/qc", headers=auth_headers(w.qa), json={"result": "pass", "defective_qty": 2}).status_code == 422
    assert w.db.scalar(select(func.count()).select_from(QualityCheck)) == 0
    # تعداد معیوب بیش از صف کنترل کیفیت
    assert w.qc(rid, "fail", "عیب", defective_qty=13).json()["code"] == "defective_exceeds"

    r = w.qc(rid, "fail", "دوخت ناصاف")
    assert r.status_code == 200 and r.json()["pending_decision"] is True and r.json()["status"] == "qc"
    assert w.client.get(f"{API}/runs/{rid}", headers=auth_headers(w.mgr)).json()["actions"] == ["decide"]
    # تا تصمیم مدیر، بازرسی تازه ممکن نیست
    assert w.qc(rid, "fail", "دوباره").json()["code"] == "decision_pending"
    assert w.qc(rid, "pass").json()["code"] == "decision_pending"


def test_decision_needs_quality_decide_and_pending_check(shop):
    w = shop
    oid, run = w.start()
    rid = run["id"]
    w.log(rid, "cutting", good=12, defective=2)
    for step in STEPS[1:]:
        w.log(rid, step, good=12)
    assert w.decide(rid, "accept").json()["code"] == "no_pending_check"          # هنوز ردی نیست
    w.qc(rid, "fail", "عیب دوخت")
    for user in (w.qa, w.prod, w.sales, w.wh):
        assert w.decide(rid, "accept", user=user).status_code == 403
    assert w.run(rid)["status"] == "qc" and w.db.scalar(select(func.count()).select_from(ProductionDisposition)) == 0
    assert w.client.post(f"{API}/runs/{rid}/decision", headers=auth_headers(w.mgr), json={"decision": "bogus"}).status_code == 422
    assert w.decide(rid, "rework").json()["code"] == "step_required"              # مرحلهٔ بازگشت لازم است
    assert w.client.post(f"{API}/runs/{rid}/decision", headers=auth_headers(w.mgr), json={"decision": "rework", "step_code": "qc"}).status_code == 422


def test_accept_defective_pieces_completes_with_full_quantity(shop):
    w = shop
    oid, run = w.start()
    rid = run["id"]
    w.log(rid, "cutting", good=12, defective=2)
    for step in STEPS[1:]:
        w.log(rid, step, good=12)
    w.qc(rid, "fail", "عیب جزئی")                      # ۱۲ قطعهٔ صف QC سالم ثبت می‌شود
    r = w.decide(rid, "accept")
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "completed" and done["accepted_qty"] == 2 and done["final_good"] == 14
    assert done["checks"][0]["decision"] == "accept" and done["checks"][0]["decided_by_name"]
    assert w.order_status(oid) == "ready" and product_stock(w) == {"C-L-B": 10, "C-M-B": 4}
    row = actions(w.db, "quality_check", "quality_check.decide")[0]
    assert row.user_id == w.mgr.id and row.before["decision"] is None and row.after["decision"] == "accept" and row.after["qty"] == 2


def test_reject_defective_pieces_writes_them_off(shop):
    w = shop
    oid, run = w.start()
    rid = run["id"]
    w.log(rid, "cutting", good=12, defective=2)
    for step in STEPS[1:]:
        w.log(rid, step, good=12)
    w.qc(rid, "fail", "غیرقابل‌استفاده")
    done = w.decide(rid, "reject").json()
    assert done["status"] == "completed" and done["rejected_qty"] == 2 and done["final_good"] == 12
    assert w.order_status(oid) == "ready"
    assert product_stock(w) == {"C-L-B": 10, "C-M-B": 2}                 # فقط ۱۲ قطعه وارد انبار محصول می‌شود


def test_reject_everything_is_not_allowed(shop):
    w = shop
    oid, run = w.start()
    rid = run["id"]
    w.finish(rid)
    r = w.qc(rid, "fail", "همه معیوب", defective_qty=14)                  # هیچ قطعهٔ سالمی نمانده
    assert r.status_code == 200 and r.json()["outstanding_defects"] == 14 and r.json()["final_good"] == 0
    rj = w.decide(rid, "reject")
    assert rj.status_code == 409 and rj.json()["code"] == "no_good_pieces"
    assert w.run(rid)["status"] == "qc" and w.db.scalar(select(func.count()).select_from(ProductionDisposition)) == 0
    assert w.decide(rid, "accept").json()["final_good"] == 14


# ---------- چرخهٔ دوباره‌کاری ----------

def test_rework_cycle_back_to_production_and_to_ready(shop):
    w = shop
    oid, run = w.start()
    rid = run["id"]
    w.finish(rid)
    assert w.order_status(oid) == "qc"
    r = w.qc(rid, "fail", "درز باز", defective_qty=3)
    assert r.json()["outstanding_defects"] == 3 and stage(r.json(), "qc")["good"] == 11

    r = w.decide(rid, "rework", "sewing")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "rework" and w.order_status(oid) == "rework" and r.json()["outstanding_defects"] == 0
    disp = w.db.scalars(select(ProductionDisposition)).one()
    assert (disp.kind, disp.qty, disp.run_id) == ("rework", 3, rid)
    assert stage(r.json(), "sewing")["input"] == 17 and stage(r.json(), "sewing")["wip"] == 3   # ۱۴ + ۳ برگشتی
    assert stage(r.json(), "ironing")["input"] == 14                                            # هنوز از دوخت ننشسته
    assert w.client.get(f"{API}/runs/{rid}", headers=auth_headers(w.prod)).json()["actions"] == ["log"]

    # ثبت نامعتبر (مرحلهٔ بدون ظرفیت) تولید را از سر نمی‌گیرد
    assert w.log(rid, "cutting", good=1).status_code == 422
    assert w.run(rid)["status"] == "rework" and w.order_status(oid) == "rework"
    assert w.qc(rid, "pass").json()["code"] == "run_not_in_qc"

    r = w.log(rid, "sewing", good=3)                  # اولین ثبت ⇒ ادامهٔ تولید
    assert r.status_code == 200 and r.json()["status"] == "in_progress" and w.order_status(oid) == "in_production"
    assert w.log(rid, "sewing", good=1).status_code == 422                                     # جا ندارد
    assert w.log(rid, "ironing", good=3).status_code == 200
    r = w.log(rid, "packaging", good=3)
    assert r.json()["status"] == "qc" and w.order_status(oid) == "qc"                          # دوباره به QC
    assert stage(r.json(), "qc")["wip"] == 3
    r = w.qc(rid, "pass")
    assert r.json()["status"] == "completed" and r.json()["final_good"] == 14
    assert w.order_status(oid) == "ready" and product_stock(w) == {"C-L-B": 10, "C-M-B": 4}
    seq = [a.action for a in actions(w.db, "order") if a.action in ("order.rework", "order.resume_production", "order.to_qc", "order.ready")]
    assert seq == ["order.to_qc", "order.rework", "order.resume_production", "order.to_qc", "order.ready"]
    assert [c["result"] for c in r.json()["checks"]] == ["fail", "pass"]


def test_rework_can_fail_again_and_loop(shop):
    w = shop
    oid, run = w.start()
    rid = run["id"]
    w.finish(rid)
    w.qc(rid, "fail", "عیب", defective_qty=2)
    w.decide(rid, "rework", "packaging")
    assert w.log(rid, "packaging", good=1, defective=1).status_code == 200            # یکی دوباره معیوب شد
    r = w.run(rid)
    assert r["status"] == "qc" and r["outstanding_defects"] == 1 and stage(r, "qc")["wip"] == 1
    assert w.qc(rid, "pass").json()["code"] == "unresolved_defects"
    assert w.qc(rid, "fail", "هنوز معیوب").status_code == 200                           # فقط قطعهٔ معیوب باقی‌مانده
    assert w.decide(rid, "reject").json()["final_good"] == 13
    assert product_stock(w) == {"C-L-B": 10, "C-M-B": 3}


# ---------- ماشین وضعیت تولید ----------

PAIRS = [(a, b) for a in RUN_STATUSES for b in RUN_STATUSES]


@pytest.mark.parametrize("src,dst", PAIRS)
def test_every_run_status_pair(src, dst):
    if dst in production.RUN_TRANSITIONS[src]:
        production.require_run_transition(src, dst)
    else:
        with pytest.raises(AppError) as exc:
            production.require_run_transition(src, dst)
        assert exc.value.status_code == 409 and exc.value.code == "invalid_transition"


def test_run_flow_matches_spec():
    t = production.RUN_TRANSITIONS
    for a, b in zip(["in_progress", "qc", "rework", "in_progress", "qc"], ["qc", "rework", "in_progress", "qc", "completed"]):
        assert b in t[a]
    assert t["completed"] == frozenset() and t["cancelled"] == frozenset()


# ---------- مجوزها، فهرست، اقدام‌ها ----------

@pytest.mark.parametrize("role,method,url,payload,expected", [
    ("production", "GET", "/runs", None, 200),
    ("quality", "GET", "/runs", None, 200),
    ("sales", "GET", "/runs", None, 403),
    ("warehouse", "GET", "/runs", None, 403),
    ("accountant", "GET", "/runs/1", None, 403),
    ("production", "POST", "/runs/999999/log", {"step_code": "cutting", "good": 1}, 404),
    ("quality", "POST", "/runs/999999/log", {"step_code": "cutting", "good": 1}, 403),
    ("sales", "POST", "/runs", {"order_id": 1}, 403),
    ("quality", "POST", "/runs", {"order_id": 1}, 403),
    ("quality", "POST", "/runs/999999/qc", {"result": "pass"}, 404),
    ("production", "POST", "/runs/999999/qc", {"result": "pass"}, 403),
    ("sales", "POST", "/runs/999999/qc", {"result": "pass"}, 403),
    ("quality", "POST", "/runs/999999/decision", {"decision": "accept"}, 403),
    ("production", "POST", "/runs/999999/decision", {"decision": "accept"}, 403),
    ("manager", "POST", "/runs/999999/decision", {"decision": "accept"}, 404),
])
def test_production_permissions(world, make_user, role, method, url, payload, expected):
    user = make_user("u_" + role, role)
    r = world.client.request(method, API + url, headers=auth_headers(user), json=payload)
    assert r.status_code == expected, r.text


def test_list_filters_and_order_action(shop):
    w = shop
    oid = w.allocated_order()
    # دکمهٔ شروع تولید فقط برای نقش‌های دارای production:log
    assert "start_production" in w.client.get(f"{API}/orders/{oid}", headers=auth_headers(w.prod)).json()["actions"]
    assert "start_production" not in w.client.get(f"{API}/orders/{oid}", headers=auth_headers(w.sales)).json()["actions"]
    _, run = w.start(oid)
    assert "start_production" not in w.client.get(f"{API}/orders/{oid}", headers=auth_headers(w.mgr)).json()["actions"]
    mh = auth_headers(w.mgr)
    page = w.client.get(f"{API}/runs", headers=mh).json()
    assert page["total"] == 1 and page["items"][0]["order_id"] == oid and page["items"][0]["ordered_qty"] == 14
    assert w.client.get(f"{API}/runs", headers=mh, params={"order_id": oid}).json()["total"] == 1
    assert w.client.get(f"{API}/runs", headers=mh, params={"status": "qc"}).json()["total"] == 0
    assert w.client.get(f"{API}/runs", headers=mh, params={"status": "bogus"}).status_code == 422
    assert w.client.get(f"{API}/runs/999999", headers=mh).status_code == 404


# ---------- هم‌زمانی: دو ثبت هم‌زمان نمی‌توانند از ورودی بگذرند ----------

def test_two_concurrent_logs_cannot_exceed_input():
    with temp_database() as url:
        engine = create_engine(url)
        with Session(engine) as db:
            seed.run_seed(db)
            role = db.scalar(select(Role).where(Role.name == "production"))
            user = User(username="p", password_hash="x", full_name="p", role_id=role.id)
            customer, product = Customer(name="c"), Product(name="کت")
            db.add_all([user, customer, product])
            db.flush()
            variant = ProductVariant(product_id=product.id, size="L", color="x", sku="K1")
            db.add(variant)
            db.flush()
            order = Order(customer_id=customer.id, status="in_production", due_date=datetime.now(timezone.utc).date() + timedelta(days=5))
            db.add(order)
            db.flush()
            db.add(OrderItem(order_id=order.id, variant_id=variant.id, qty=10, unit_price=100))
            run = ProductionRun(order_id=order.id, status="in_progress")
            db.add(run)
            db.commit()
            ids = (user.id, run.id)
        engine.dispose()
        actor = SimpleNamespace(id=ids[0])
        fn = lambda db: production.log_result(db, actor, None, ids[1], "cutting", 10, 0, 0)  # noqa: E731
        res = _concurrent(url, fn, fn)
        assert sum(isinstance(r, dict) for r in res) == 1 and sum(isinstance(r, AppError) for r in res) == 1, res
        engine = create_engine(url)
        with Session(engine) as db:
            assert db.scalar(select(func.sum(ProductionLog.good_qty))) == 10
        engine.dispose()
