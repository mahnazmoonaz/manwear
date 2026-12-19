"""مرحلهٔ ۳.۱ تا ۳.۳: زیرساخت AI، ابزارهای فقط‌خواندنی، پرسش‌وپاسخ، خلاصهٔ روزانه و زمان‌بند (بدون تماس واقعی به مدل)."""
import json
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.ai import agent, tools
from app.ai.client import AiUnavailable, OpenAICompatClient
from app.ai.schemas import InvalidAiOutput, parse_suggestion
from app.api.ai import get_llm
from app.core.config import Settings, settings
from app.core.timeutil import local_today
from app.jobs import scheduler as jobs
from app.main import app, create_app
from app.models import AiSuggestion, AuditLog, Customer, Material, MaterialMove, Order, User
from app.services import ai as ai_service
from tests.conftest import auth_headers

API = "/api/v1"


class FakeLLM:
    model = "fake-model"

    def __init__(self, *script):
        self.script, self.calls = list(script), []

    def chat(self, messages, tools=None):
        self.calls.append({"messages": json.loads(json.dumps(messages, default=str)), "tools": tools})
        return self.script.pop(0)


def call(name, args=None, cid="c1"):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args or {})}}]}


def final(text):
    return {"role": "assistant", "content": text}


@pytest.fixture
def env(client, seeded, make_user):
    o = type("E", (), {})()
    o.db, o.client = seeded, client
    o.mgr, o.sales, o.wh = make_user("mgr", "manager"), make_user("seller", "sales"), make_user("wh", "warehouse")
    o.customer = Customer(name="مزون راد")
    seeded.add(o.customer)
    seeded.flush()
    o.late = Order(customer_id=o.customer.id, status="in_production", due_date=date(2020, 1, 1), total_price=5_000_000)
    o.ontime = Order(customer_id=o.customer.id, status="approved", due_date=local_today() + timedelta(days=30), total_price=1_000)
    o.mat = Material(name="پارچه", unit="متر", min_stock=20)
    seeded.add_all([o.late, o.ontime, o.mat])
    seeded.flush()
    seeded.add(MaterialMove(material_id=o.mat.id, qty=5, type="receipt", unit_cost=100_000))
    seeded.flush()

    def use(llm):
        app.dependency_overrides[get_llm] = lambda: llm
        return llm
    o.use = use
    yield o
    app.dependency_overrides.pop(get_llm, None)


def ask(env, question, user=None):
    return env.client.post(f"{API}/ai/ask", headers=auth_headers(user or env.mgr), json={"question": question})


def n(env, model):
    return env.db.scalar(select(func.count()).select_from(model))


# ---------- ابزارها ----------

def test_tools_are_filtered_by_role(env):
    names = lambda u: {t.name for t in tools.tools_for(env.db, u)}  # noqa: E731
    assert names(env.mgr) == set(tools.TOOLS)
    assert names(env.sales) == {"get_orders", "get_sales_summary", "get_customers_summary"}
    assert names(env.wh) == {"get_orders", "get_stock", "get_material_needs"}


def test_unpermitted_or_invalid_tool_calls_return_errors_not_data(env):
    assert "دسترسی ندارد" in tools.run_tool(env.db, env.sales, "get_financial_summary", {})["error"]
    assert "دسترسی ندارد" in tools.run_tool(env.db, env.sales, "get_stock", {})["error"]
    assert "ناشناخته" in tools.run_tool(env.db, env.mgr, "drop_tables", {})["error"]
    assert "limit" in tools.run_tool(env.db, env.mgr, "get_orders", {"limit": 99})["error"]
    assert "limit" in tools.run_tool(env.db, env.mgr, "get_orders", {"limit": True})["error"]
    assert "YYYY-MM-DD" in tools.run_tool(env.db, env.mgr, "get_sales_summary", {"date_from": "12/01"})["error"]
    assert "366" in tools.run_tool(env.db, env.mgr, "get_sales_summary", {"date_from": "2020-01-01", "date_to": "2022-01-01"})["error"]
    assert "وضعیت" in tools.run_tool(env.db, env.mgr, "get_orders", {"status": "x'; DROP TABLE orders;--"})["error"]
    assert "order_id" in tools.run_tool(env.db, env.mgr, "get_material_needs", {"order_id": "1"})["error"]


def test_tools_return_time_and_records_and_never_write(env):
    before = {m: n(env, m) for m in (Order, Material, MaterialMove, AuditLog, AiSuggestion, Customer, User)}
    out = tools.run_tool(env.db, env.mgr, "get_orders", {"overdue_only": True})
    assert out["as_of"].endswith("+00:00") and out["records"] == [{"entity": "order", "id": env.late.id}]
    order = out["data"]["orders"][0]
    assert order["overdue"] is True and order["due_date_jalali"] == "1398/10/11" and order["total_price"] == 5_000_000
    stock = tools.run_tool(env.db, env.mgr, "get_stock", {"below_min_only": True})["data"]["materials"][0]
    assert (stock["name"], stock["stock"], stock["min_stock"], stock["below_min"]) == ("پارچه", 5, 20, True)
    for name in tools.TOOLS:
        args = {"order_id": env.late.id} if name == "get_material_needs" else {}
        assert "error" not in tools.run_tool(env.db, env.mgr, name, args), name
    assert before == {m: n(env, m) for m in before}


def test_tool_output_has_no_user_or_secret_fields(env):
    blob = json.dumps([tools.run_tool(env.db, env.mgr, name, {"order_id": env.late.id} if name == "get_material_needs" else {}) for name in tools.TOOLS], ensure_ascii=False)
    assert "password" not in blob and "hash" not in blob and "mgr" not in blob


def test_ai_package_has_no_write_operations():
    forbidden = ("db.add(", "db.commit(", "db.flush(", "db.delete(", "insert(", "update(", "delete(", "purchasing", "orders_service", "create_request")
    for path in Path("app/ai").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in text, f"{path.name} شامل عملیات نوشتن است: {token}"


# ---------- پرسش‌وپاسخ ----------

def test_grounded_answer_returns_sources_and_audit(env):
    llm = env.use(FakeLLM(call("get_orders", {"overdue_only": True}), final(f"یک سفارش دارای تأخیر است: سفارش {env.late.id} به مبلغ ۵٬۰۰۰٬۰۰۰ ریال.")))
    r = ask(env, "کدام سفارش‌ها دیر شده‌اند؟")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["answer_withheld"] is False and body["tools_used"] == ["get_orders"]
    assert body["sources"][0]["records"] == [{"entity": "order", "id": env.late.id}] and body["sources"][0]["as_of"]
    assert any(t["function"]["name"] == "get_orders" for t in llm.calls[0]["tools"])
    row = env.db.scalar(select(AuditLog).where(AuditLog.action == "ai.ask"))
    assert row.user_id == env.mgr.id and row.after["tools"] == ["get_orders"] and row.after["withheld"] is False


def test_answer_with_invented_numbers_is_withheld(env):
    env.use(FakeLLM(call("get_orders", {"overdue_only": True}), final("۴۲ سفارش دیر شده و فروش ۹۹٬۰۰۰ ریال است.")))
    body = ask(env, "وضعیت چطور است؟").json()
    assert body["answer_withheld"] is True and "42" in body["ungrounded_numbers"] and "99000" in body["ungrounded_numbers"]
    assert "۴۲" not in body["answer"] and "نمایش داده نمی‌شود" in body["answer"]


def test_number_without_any_tool_call_is_withheld(env):
    env.use(FakeLLM(final("موجودی ۳۰۰ متر است.")))
    assert ask(env, "موجودی پارچه؟").json()["answer_withheld"] is True
    env.use(FakeLLM(final("برای این سؤال داده‌ای ندارم.")))
    assert ask(env, "سؤال بی‌عدد").json()["answer_withheld"] is False


def test_model_cannot_reach_tools_outside_users_permissions(env):
    sales = env.sales
    env.db.flush()
    from app.models import Permission, RolePermission
    perm = env.db.scalar(select(Permission).where(Permission.code == "ai:use"))
    env.db.add(RolePermission(role_id=sales.role_id, permission_id=perm.id))
    env.db.flush()
    llm = env.use(FakeLLM(call("get_financial_summary"), final("به این داده دسترسی ندارم.")))
    body = ask(env, "سود امسال؟", user=sales).json()
    assert body["sources"] == [] and body["answer_withheld"] is False
    offered = {t["function"]["name"] for t in llm.calls[0]["tools"]}
    assert "get_financial_summary" not in offered
    tool_msg = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"][0]
    assert "دسترسی ندارد" in tool_msg["content"]


def test_ask_requires_permission_and_enabled_and_valid_question(env):
    assert ask(env, "سلام دنیا", user=env.sales).status_code == 403            # sales مجوز ai:use ندارد
    assert env.client.post(f"{API}/ai/ask", json={"question": "سلام"}).status_code == 401
    env.use(FakeLLM())
    assert env.client.post(f"{API}/ai/ask", headers=auth_headers(env.mgr), json={"question": "x"}).status_code == 422
    assert env.client.post(f"{API}/ai/ask", headers=auth_headers(env.mgr), json={"question": "a" * 1001}).status_code == 422
    app.dependency_overrides.pop(get_llm, None)
    r = ask(env, "با AI غیرفعال")                                               # بدون override: AI_ENABLED=false
    assert r.status_code == 503 and r.json()["code"] == "ai_disabled"
    assert env.client.get(f"{API}/ai/status", headers=auth_headers(env.mgr)).json() == {"enabled": False, "model": None}
    assert env.client.get(f"{API}/ai/suggestions", headers=auth_headers(env.mgr)).status_code == 200


def test_ask_is_rate_limited_per_user(env, monkeypatch):
    monkeypatch.setattr(settings, "ai_max_asks_per_hour", 2)
    env.use(FakeLLM(*[final("بدون عدد") for _ in range(5)]))
    assert [ask(env, "سؤال شماره یک").status_code, ask(env, "سؤال شماره دو").status_code] == [200, 200]
    r = ask(env, "سؤال شماره سه")
    assert r.status_code == 429 and r.json()["code"] == "too_many_asks" and int(r.headers["Retry-After"]) > 0


def test_invalid_model_loop_is_a_clean_502(env):
    env.use(FakeLLM(*[call("get_orders") for _ in range(agent.MAX_ROUNDS)]))
    r = ask(env, "حلقهٔ بی‌پایان")
    assert r.status_code == 502 and r.json()["code"] == "ai_invalid_output"


# ---------- پیشنهاد: schema و خلاصه ----------

GOOD = {
    "kind": "summary", "title": "خلاصهٔ امروز", "reasons": ["سفارش دیر شده است"],
    "evidence": [{"entity": "order", "id": 0, "metric": "total_price", "value": 5000000}],
    "proposed_action": {"type": "acknowledge", "params": {}}, "confidence": 0.8,
}


def good(env, **over):
    d = json.loads(json.dumps(GOOD))
    d["evidence"][0]["id"] = env.late.id
    d.update(over)
    return d


def test_schema_rejects_invalid_model_output():
    parse_suggestion(json.dumps(GOOD))
    parse_suggestion("```json\n" + json.dumps(GOOD) + "\n```")
    for bad in ("not json", "[]", json.dumps({**GOOD, "confidence": 1.5}), json.dumps({**GOOD, "kind": "hack"}),
                json.dumps({**GOOD, "evidence": []}), json.dumps({**GOOD, "extra": 1}), json.dumps({**GOOD, "reasons": []}),
                json.dumps({**GOOD, "proposed_action": {"type": "x", "params": {}, "sql": "DROP"}})):
        with pytest.raises(InvalidAiOutput):
            parse_suggestion(bad)


def summary(env, payload, llm_first=True):
    env.use(FakeLLM(call("get_orders", {"overdue_only": True}), final(json.dumps(payload, ensure_ascii=False))))
    return env.client.post(f"{API}/ai/summary", headers=auth_headers(env.mgr))


def test_valid_summary_is_stored_as_proposed_without_touching_business_data(env):
    orders_before = [(o.id, o.status, o.total_price) for o in env.db.scalars(select(Order).order_by(Order.id))]
    r = summary(env, good(env, title="سفارش دیر شده: ۱ مورد", reasons=[f"سفارش {env.late.id} با مبلغ ۵٬۰۰۰٬۰۰۰ ریال دیر شده است."]))
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["status"] == "proposed" and s["kind"] == "summary" and s["model"] == "fake-model"
    assert s["payload"]["proposed_action"] == {"type": "acknowledge", "params": {}} and s["evidence"][0]["id"] == env.late.id
    assert orders_before == [(o.id, o.status, o.total_price) for o in env.db.scalars(select(Order).order_by(Order.id))]
    assert env.db.scalar(select(AuditLog).where(AuditLog.action == "ai.suggestion.create")).user_id == env.mgr.id


@pytest.mark.parametrize("mutate,reason", [
    (lambda d, e: d["evidence"][0].update(id=99999), "رکورد ناشناخته"),
    (lambda d, e: d["evidence"][0].update(value=12345), "مقدار evidence در داده نیست"),
    (lambda d, e: d.update(title="۷۷ سفارش دیر شده"), "عدد بدون ارجاع در عنوان"),
    (lambda d, e: d["reasons"].append("فروش ۸۸٬۰۰۰ ریال"), "عدد بدون ارجاع در دلایل"),
    (lambda d, e: d.update(kind="anomaly"), "نوع اشتباه"),
    (lambda d, e: d.update(proposed_action={"type": "create_purchase_request", "params": {"order_id": 1}}), "عملیات تغییردهنده"),
])
def test_unverifiable_summary_is_rejected_and_nothing_is_saved(env, mutate, reason):
    payload = good(env)
    mutate(payload, env)
    r = summary(env, payload)
    assert r.status_code == 502 and r.json()["code"] == "ai_invalid_output", reason
    assert n(env, AiSuggestion) == 0


def test_summary_without_any_tool_data_is_rejected(env):
    env.use(FakeLLM(final(json.dumps(good(env)))))
    assert env.client.post(f"{API}/ai/summary", headers=auth_headers(env.mgr)).status_code == 502
    assert n(env, AiSuggestion) == 0


# ---------- تصمیم‌گیری ----------

def make(env, action=None, kind="summary"):
    payload = good(env)
    if action:
        payload["proposed_action"] = action
    return ai_service.store_suggestion(env.db, env.mgr.id, parse_suggestion(payload) if kind == "summary" else parse_suggestion({**payload, "kind": kind}), "fake")


def decide(env, sid, decision, params=None, user=None):
    body = {"decision": decision, **({"params": params} if params is not None else {})}
    return env.client.post(f"{API}/ai/suggestions/{sid}/decide", headers=auth_headers(user or env.mgr), json=body)


def test_approve_acknowledge_records_decision_and_audit(env):
    s = make(env)
    r = decide(env, s["id"], "approve")
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["decided_by"] == env.mgr.id and r.json()["decided_at"]
    row = env.db.scalar(select(AuditLog).where(AuditLog.action == "ai.suggestion.approve"))
    assert row.before == {"status": "proposed"} and row.after["status"] == "approved"
    assert decide(env, s["id"], "reject").status_code == 409                    # تصمیم دوباره ممکن نیست
    assert decide(env, 9999, "approve").status_code == 404


def test_reject_changes_only_the_suggestion(env):
    s = make(env, action={"type": "create_purchase_request", "params": {"order_id": env.late.id}})
    assert decide(env, s["id"], "reject").json()["status"] == "rejected"
    from app.models import PurchaseRequest
    assert n(env, PurchaseRequest) == 0


def test_failed_rules_leave_suggestion_proposed(env):
    s = make(env, action={"type": "create_purchase_request", "params": {"order_id": env.late.id}})
    r = decide(env, s["id"], "approve")                                         # سفارش «در انتظار خرید» نیست
    assert r.status_code == 409 and r.json()["code"] == "order_not_waiting_purchase"
    assert env.db.get(AiSuggestion, s["id"]).status == "proposed"
    assert not env.db.scalar(select(AuditLog).where(AuditLog.action == "ai.suggestion.approve"))


def test_handler_permission_and_params_are_enforced(env, make_user):
    s = make(env, action={"type": "create_purchase_request", "params": {"order_id": env.late.id}})
    from app.models import Permission, Role, RolePermission
    role = Role(name="ai_only", description="x")
    env.db.add(role)
    env.db.flush()
    env.db.add(RolePermission(role_id=role.id, permission_id=env.db.scalar(select(Permission.id).where(Permission.code == "ai:use"))))
    env.db.flush()
    from app.core import security
    ai_user = User(username="ai_only", password_hash=security.hash_password("Passw0rd-test"), role_id=role.id, is_active=True)
    env.db.add(ai_user)
    env.db.flush()
    assert decide(env, s["id"], "approve", user=ai_user).status_code == 403    # مجوز purchase:request ندارد
    assert decide(env, s["id"], "modify").status_code == 422                    # modify بدون params
    assert decide(env, s["id"], "modify", {"order_id": "1"}).status_code == 422
    assert decide(env, s["id"], "modify", {"order_id": 1, "sql": "x"}).status_code == 422
    assert decide(env, s["id"], "bogus").status_code == 422
    assert env.db.get(AiSuggestion, s["id"]).status == "proposed"


def test_unsupported_or_legacy_payload_can_only_be_rejected(env):
    legacy = AiSuggestion(kind="reorder", status="proposed", model="demo", payload={"title": "قدیمی", "message": "بدون proposed_action"}, evidence=[])
    unknown = make(env, action={"type": "delete_everything", "params": {}})
    env.db.add(legacy)
    env.db.flush()
    for sid in (legacy.id, unknown["id"]):
        r = decide(env, sid, "approve")
        assert r.status_code == 422 and r.json()["code"] == "unsupported_action"
    assert decide(env, legacy.id, "reject").json()["status"] == "rejected"


def test_listing_filters_and_expiry(env):
    a, b = make(env), make(env)
    decide(env, a["id"], "reject")
    items = env.client.get(f"{API}/ai/suggestions", headers=auth_headers(env.mgr), params={"status": "proposed"}).json()
    assert [i["id"] for i in items["items"]] == [b["id"]] and items["total"] == 1
    assert env.client.get(f"{API}/ai/suggestions", headers=auth_headers(env.mgr), params={"status": "nope"}).status_code == 422
    row = env.db.get(AiSuggestion, b["id"])
    row.created_at = row.created_at - timedelta(days=8)
    env.db.flush()
    assert ai_service.expire_old(env.db) == 1 and env.db.get(AiSuggestion, b["id"]).status == "expired"
    assert decide(env, b["id"], "approve").status_code == 409


# ---------- کلاینت ----------

def test_client_never_leaks_key_and_sends_tools(monkeypatch):
    sent = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        sent.update(url=url, json=json, headers=headers)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "سلام"}}]}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    c = OpenAICompatClient("https://api.deepseek.com/", "sk-secret", "deepseek-chat")
    assert c.chat([{"role": "user", "content": "x"}], tools=[{"type": "function"}])["content"] == "سلام"
    assert sent["url"] == "https://api.deepseek.com/chat/completions" and sent["json"]["tools"] and sent["headers"]["Authorization"] == "Bearer sk-secret"

    def boom(*a, **k):
        raise httpx.ConnectError("failed with Bearer sk-secret")

    monkeypatch.setattr(httpx, "post", boom)
    with pytest.raises(AiUnavailable) as exc:
        c.chat([])
    assert "sk-secret" not in str(exc.value.message) and exc.value.__cause__ is None


# ---------- زمان‌بند ----------

def test_scheduler_only_exists_when_ai_enabled_with_key():
    assert build_none(Settings(ai_enabled=False, ai_api_key="k"))
    nokey = jobs.build_scheduler(Settings(ai_enabled=True, ai_api_key=""))     # تحلیل آماری بی‌کلید هم اجرا می‌شود، خلاصه نه
    nokey.start(paused=True)
    try:
        assert nokey.get_job("daily_analyses") and nokey.get_job("daily_summary") is None
    finally:
        nokey.shutdown(wait=False)
    sched = jobs.build_scheduler(Settings(ai_enabled=True, ai_api_key="k", ai_daily_summary_time="06:45"))
    trigger = str(sched.get_job("daily_summary").trigger) if sched.get_job("daily_summary") else None
    sched.start(paused=True)
    try:
        trigger = str(sched.get_job("daily_summary").trigger)
        assert "hour='6'" in trigger and "minute='45'" in trigger and sched.get_job("expire_suggestions")
    finally:
        sched.shutdown(wait=False)
    assert jobs.parse_time("bad") == (7, 0) and jobs.parse_time("25:00") == (7, 0) and jobs.parse_time("7:05") == (7, 5)


def build_none(cfg):
    return jobs.build_scheduler(cfg) is None


def test_app_lifespan_starts_and_stops_scheduler():
    on = create_app(Settings(ai_enabled=True, ai_api_key="k"))
    with TestClient(on) as c:
        assert on.state.scheduler.running and c.get(f"{API}/health").status_code == 200
    assert not on.state.scheduler.running
    off = create_app(Settings(ai_enabled=False))
    with TestClient(off) as c:
        assert off.state.scheduler is None and c.get(f"{API}/health").status_code == 200


class _Ctx:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db

    def __exit__(self, *a):
        return False


def test_daily_summary_job_runs_once_per_day_and_never_stores_garbage(env):
    factory = lambda: _Ctx(env.db)  # noqa: E731
    env.db.commit()  # کار پس‌زمینه روی خطا rollback می‌کند؛ داده‌های فیکسچر باید قبلش commit شده باشند
    # خروجی نامعتبر یا حلقهٔ بی‌پایان: هیچ پیشنهادی ذخیره نمی‌شود و برنامه نمی‌افتد
    assert jobs.run_daily_summary(factory, llm=FakeLLM(call("get_orders"), final("این JSON نیست"))) is None and n(env, AiSuggestion) == 0
    assert jobs.run_daily_summary(factory, llm=FakeLLM(*[call("get_orders")] * 6)) is None and n(env, AiSuggestion) == 0
    llm = FakeLLM(call("get_orders", {"overdue_only": True}), final(json.dumps(good(env), ensure_ascii=False)))
    first = jobs.run_daily_summary(factory, llm=llm)
    assert first is not None and n(env, AiSuggestion) == 1
    row = env.db.get(AiSuggestion, first)
    assert row.kind == "summary" and row.created_by == env.mgr.id and row.model == "fake-model"
    assert jobs.run_daily_summary(factory, llm=FakeLLM()) is None and n(env, AiSuggestion) == 1   # امروز ساخته شده


def test_daily_summary_needs_a_manager_or_admin(env):
    env.db.query(User).filter(User.id == env.mgr.id).update({"is_active": False})
    env.db.flush()
    assert jobs.pick_summary_user(env.db) is None
    assert jobs.run_daily_summary(lambda: _Ctx(env.db), llm=FakeLLM()) is None


@pytest.mark.parametrize("status,needle", [
    (401, "AI_API_KEY"), (402, "شارژ"), (404, "AI_MODEL"), (400, "AI_MODEL"), (429, "فعلاً"), (503, "خطای داخلی"), (418, "پذیرفته نشد"),
])
def test_client_explains_http_failures_without_leaking_secrets(monkeypatch, status, needle):
    def fake_post(url, json=None, headers=None, timeout=None):
        return httpx.Response(status, json={"error": {"message": "Bearer sk-secret leaked"}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    with pytest.raises(AiUnavailable) as exc:
        OpenAICompatClient("https://x.test", "sk-secret", "m").chat([])
    assert needle in exc.value.message and "sk-secret" not in exc.value.message and "leaked" not in exc.value.message


@pytest.mark.parametrize("error,needle", [
    (httpx.ConnectTimeout("t"), "زمان مجاز"), (httpx.ConnectError("c"), "اتصال سرور"), (httpx.ReadError("r"), "اتصال سرور"),
])
def test_client_explains_network_failures(monkeypatch, error, needle):
    def boom(*a, **k):
        raise error

    monkeypatch.setattr(httpx, "post", boom)
    with pytest.raises(AiUnavailable) as exc:
        OpenAICompatClient("https://x.test", "sk-secret", "m").chat([])
    assert needle in exc.value.message


def test_client_unreadable_success_body(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(200, json={"unexpected": 1}, request=httpx.Request("POST", "https://x.test")))
    with pytest.raises(AiUnavailable) as exc:
        OpenAICompatClient("https://x.test", "k", "m").chat([])
    assert "قابل‌خواندن نبود" in exc.value.message
