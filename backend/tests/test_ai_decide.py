"""تأیید پیشنهاد AI روی سفارش واقعی دارای کسری: عملیات فقط از مسیر قاعدهٔ قطعی خرید انجام می‌شود."""
from sqlalchemy import select

from app.ai.schemas import parse_suggestion
from app.models import AiSuggestion, AuditLog, PurchaseRequest, PurchaseRequestItem
from app.services import ai as ai_service
from tests.conftest import auth_headers
from tests.test_purchasing import buy, short_order  # noqa: F401  (buy = فیکسچر مشترک)
from tests.test_stock import world  # noqa: F401

API = "/api/v1"


def suggest(w, order_id):
    s = parse_suggestion({
        "kind": "reorder", "title": "کسری مواد سفارش", "reasons": ["موجودی کافی نیست"],
        "evidence": [{"entity": "order", "id": order_id, "metric": "shortfall_lines", "value": 3}],
        "proposed_action": {"type": "create_purchase_request", "params": {"order_id": order_id}}, "confidence": 0.9,
    })
    return ai_service.store_suggestion(w.db, w.mgr.id, s, "fake")


def decide(w, sid, decision, params=None):
    body = {"decision": decision, **({"params": params} if params is not None else {})}
    return w.client.post(f"{API}/ai/suggestions/{sid}/decide", headers=auth_headers(w.mgr), json=body)


def test_nothing_changes_until_a_human_approves(buy):
    w = buy
    oid = short_order(w)
    s = suggest(w, oid)
    assert w.db.scalar(select(PurchaseRequest.id)) is None                       # فقط پیشنهاد؛ هیچ رکورد خریدی نیست
    assert w.db.get(AiSuggestion, s["id"]).status == "proposed"


def test_approve_creates_purchase_request_by_deterministic_rule_and_logs_both(buy):
    w = buy
    oid = short_order(w)
    s = suggest(w, oid)
    r = decide(w, s["id"], "approve")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"
    req = w.db.scalar(select(PurchaseRequest).where(PurchaseRequest.order_id == oid))
    assert req is not None and req.status == "requested" and req.created_by == w.mgr.id
    assert len(w.db.scalars(select(PurchaseRequestItem).where(PurchaseRequestItem.request_id == req.id)).all()) == 3
    actions = [a.action for a in w.db.scalars(select(AuditLog).order_by(AuditLog.id))]
    assert "purchase_request.create" in actions and "ai.suggestion.approve" in actions
    approve = w.db.scalar(select(AuditLog).where(AuditLog.action == "ai.suggestion.approve"))
    assert approve.after["result"]["purchase_request_id"] == req.id and approve.after["params"] == {"order_id": oid}
    # تأیید دوباره یا پیشنهاد تکراری برای همان سفارش، درخواست دوم نمی‌سازد
    assert decide(w, s["id"], "approve").status_code == 409
    s2 = suggest(w, oid)
    r2 = decide(w, s2["id"], "approve")
    assert r2.status_code == 409 and r2.json()["code"] == "request_exists"
    assert len(w.db.scalars(select(PurchaseRequest)).all()) == 1
    assert w.db.get(AiSuggestion, s2["id"]).status == "proposed"


def test_modify_executes_the_corrected_params_not_the_original(buy):
    w = buy
    oid = short_order(w)
    s = suggest(w, oid + 1000)                                                   # پیشنهاد با شناسهٔ سفارشِ اشتباه
    assert decide(w, s["id"], "approve").status_code == 404                      # قاعدهٔ سرویس: سفارش وجود ندارد
    r = decide(w, s["id"], "modify", {"order_id": oid})
    assert r.status_code == 200 and r.json()["status"] == "modified"
    assert r.json()["payload"]["proposed_action"]["params"] == {"order_id": oid}
    assert w.db.scalar(select(PurchaseRequest).where(PurchaseRequest.order_id == oid)) is not None
    row = w.db.scalar(select(AuditLog).where(AuditLog.action == "ai.suggestion.modify"))
    assert row.after["params"] == {"order_id": oid}
