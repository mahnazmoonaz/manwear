"""چرخهٔ پیشنهادهای هوش مصنوعی: ذخیره، فهرست، تأیید/رد/اصلاح و اجرای عملیات فقط از مسیر سرویس‌های قطعی.

مدل هرگز چیزی را اجرا نمی‌کند: بعد از تأیید کاربرِ دارای مجوز، همان قواعد سرویس‌ها دوباره بررسی می‌شود
(مثلاً ساخت درخواست خرید فقط برای سفارشِ «در انتظار خرید» با کسری واقعی) و نتیجه در audit_log ثبت می‌شود.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.schemas import SuggestionIn
from app.core.errors import AppError
from app.core.timeutil import local_today
from app.models import AiSuggestion, User
from app.models.ai_audit import SUGGESTION_KINDS, SUGGESTION_STATUSES
from app.services import audit
from app.services import auth as auth_service
from app.services import purchasing, reporting


@dataclass(frozen=True)
class ActionHandler:
    permission: str
    run: Callable[[Session, User, str | None, dict], dict]
    validate: Callable[[dict], dict]


def _no_params(params: dict) -> dict:
    if params:
        raise AppError(422, "validation_error", "این عملیات پارامتر نمی‌گیرد.")
    return {}


def _purchase_params(params: dict) -> dict:
    order_id = params.get("order_id")
    if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1 or set(params) != {"order_id"}:
        raise AppError(422, "validation_error", "پارامتر order_id باید عدد صحیح مثبت باشد.")
    return {"order_id": order_id}


HANDLERS: dict[str, ActionHandler] = {
    # فقط «دیدم/متوجه شدم»؛ هیچ داده کسب‌وکاری تغییر نمی‌کند
    "acknowledge": ActionHandler("ai:use", lambda db, u, ip, p: {}, _no_params),
    # ساخت درخواست خرید از کسری مواد سفارش (قاعدهٔ قطعی purchasing.create_request)
    "create_purchase_request": ActionHandler(
        "purchase:request",
        lambda db, u, ip, p: {"purchase_request_id": purchasing.create_request(db, u, ip, p["order_id"])["id"]},
        _purchase_params,
    ),
}


def _view(row: AiSuggestion) -> dict:
    return {
        "id": row.id, "kind": row.kind, "status": row.status, "payload": row.payload, "evidence": row.evidence,
        "model": row.model, "created_at": row.created_at, "decided_by": row.decided_by, "decided_at": row.decided_at,
    }


def store_suggestion(db: Session, created_by: int | None, s: SuggestionIn, model: str | None, extra: dict | None = None) -> dict:
    row = AiSuggestion(
        kind=s.kind, status="proposed", model=model, created_by=created_by,
        payload={"title": s.title, "reasons": s.reasons, "proposed_action": s.proposed_action.model_dump(), "confidence": s.confidence, **(extra or {})},
        evidence=[e.model_dump() for e in s.evidence],
    )
    db.add(row)
    db.flush()
    audit.record(db, user_id=created_by, action="ai.suggestion.create", entity="ai_suggestion", entity_id=row.id, before=None,
                 after={"kind": row.kind, "title": s.title, "proposed_action": s.proposed_action.model_dump(), "model": model})
    db.commit()
    return _view(row)


def list_suggestions(db: Session, *, status: str | None, kind: str | None, limit: int, offset: int) -> dict:
    conds = []
    if status:
        if status not in SUGGESTION_STATUSES:
            raise AppError(422, "validation_error", "وضعیت واردشده معتبر نیست.")
        conds.append(AiSuggestion.status == status)
    if kind:
        if kind not in SUGGESTION_KINDS:
            raise AppError(422, "validation_error", "نوع واردشده معتبر نیست.")
        conds.append(AiSuggestion.kind == kind)
    total = db.scalar(select(func.count()).select_from(AiSuggestion).where(*conds)) or 0
    rows = db.scalars(select(AiSuggestion).where(*conds).order_by(AiSuggestion.id.desc()).limit(limit).offset(offset)).all()
    return {"items": [_view(r) for r in rows], "total": total, "limit": limit, "offset": offset}


def decide(db: Session, actor: User, ip: str | None, suggestion_id: int, decision: str, params: dict | None) -> dict:
    row = db.scalar(select(AiSuggestion).where(AiSuggestion.id == suggestion_id).with_for_update())
    if row is None:
        raise AppError(404, "suggestion_not_found", "پیشنهاد پیدا نشد.")
    if row.status != "proposed":
        raise AppError(409, "suggestion_decided", "دربارهٔ این پیشنهاد قبلاً تصمیم گرفته شده است.")
    before = {"status": row.status}
    now = datetime.now(timezone.utc)

    if decision == "reject":
        row.status, row.decided_by, row.decided_at = "rejected", actor.id, now
        db.flush()
        audit.record(db, user_id=actor.id, action="ai.suggestion.reject", entity="ai_suggestion", entity_id=row.id, before=before, after={"status": "rejected"}, ip=ip)
        db.commit()
        return _view(row)

    action = (row.payload or {}).get("proposed_action")
    if not isinstance(action, dict) or action.get("type") not in HANDLERS:
        raise AppError(422, "unsupported_action", "برای این پیشنهاد عملیات قابل‌اجرا تعریف نشده است؛ فقط می‌توانید آن را رد کنید.")
    handler = HANDLERS[action["type"]]
    if not auth_service.has_permission(db, actor, handler.permission):
        raise AppError(403, "forbidden", "شما اجازه انجام این کار را ندارید.")
    if decision == "modify":
        if params is None:
            raise AppError(422, "validation_error", "برای اصلاح، پارامترهای جدید را بفرستید.")
        use = handler.validate(params)
    else:
        use = handler.validate(dict(action.get("params") or {}))

    result = handler.run(db, actor, ip, use)  # قواعد قطعی دوباره بررسی می‌شود؛ خطا = هیچ تصمیمی ثبت نمی‌شود
    row = db.scalar(select(AiSuggestion).where(AiSuggestion.id == suggestion_id).with_for_update())
    new_status = "modified" if decision == "modify" else "approved"
    row.status, row.decided_by, row.decided_at = new_status, actor.id, now
    if decision == "modify":
        row.payload = {**row.payload, "proposed_action": {"type": action["type"], "params": use}}
    db.flush()
    audit.record(
        db, user_id=actor.id, action=f"ai.suggestion.{'modify' if decision == 'modify' else 'approve'}", entity="ai_suggestion",
        entity_id=row.id, before=before, after={"status": new_status, "action": action["type"], "params": use, "result": result}, ip=ip,
    )
    db.commit()
    return _view(row)


def expire_old(db: Session, days: int = 7) -> int:
    """پیشنهادهای بی‌تصمیم قدیمی را منقضی می‌کند (برای اینکه تصمیم روی داده کهنه گرفته نشود)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.scalars(select(AiSuggestion).where(AiSuggestion.status == "proposed", AiSuggestion.created_at < cutoff).with_for_update()).all()
    for row in rows:
        row.status = "expired"
        audit.record(db, user_id=None, action="ai.suggestion.expire", entity="ai_suggestion", entity_id=row.id, before={"status": "proposed"}, after={"status": "expired"})
    db.commit()
    return len(rows)


def has_summary_today(db: Session) -> bool:
    """خلاصهٔ مدیریتی امروز ساخته شده؟ (تحلیل‌های آماری که kind=summary دارند با کلید `analysis` شمرده نمی‌شوند.)"""
    start, end = reporting._range(local_today(), local_today())
    rows = db.scalars(select(AiSuggestion).where(AiSuggestion.kind == "summary", AiSuggestion.created_at >= start, AiSuggestion.created_at < end)).all()
    return any("analysis" not in (r.payload or {}) for r in rows)
