from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.ai import agent
from app.ai.client import LLM, AiUnavailable, OpenAICompatClient
from app.ai.schemas import InvalidAiOutput
from app.core.config import settings
from app.core.deps import client_ip, get_db
from app.core.errors import AppError
from app.core.permissions import require_permission
from app.core.ratelimit import ask_limiter
from app.models import User
from app.schemas.ai_api import AnalyzeOut, AskIn, AskOut, DecideIn, StatusOut, SuggestionOut, SuggestionPage
from app.services import ai as ai_service
from app.services import ai_analyses
from app.services import audit

router = APIRouter(prefix="/ai", tags=["ai"])
use_ai = require_permission("ai:use")


def get_llm() -> LLM:
    """با AI_ENABLED=false یا بدون کلید، هیچ تماسی به بیرون زده نمی‌شود (در تست‌ها override می‌شود)."""
    if not settings.ai_enabled:
        raise AppError(503, "ai_disabled", "دستیار هوشمند غیرفعال است.")
    if not settings.ai_api_key:
        raise AppError(503, "ai_not_configured", "کلید سرویس هوش مصنوعی تنظیم نشده است.")
    return OpenAICompatClient(settings.ai_base_url, settings.ai_api_key, settings.ai_model)


@router.get("/status", response_model=StatusOut)
def status(_: User = Depends(use_ai)):
    return {"enabled": settings.ai_enabled and bool(settings.ai_api_key), "model": settings.ai_model if settings.ai_enabled else None}


@router.post("/ask", response_model=AskOut)
def ask(body: AskIn, user: User = Depends(use_ai), db: Session = Depends(get_db), llm: LLM = Depends(get_llm), ip: str | None = Depends(client_ip)):
    key = f"ask:{user.id}"
    wait = ask_limiter.retry_after([(key, settings.ai_max_asks_per_hour)], 3600)
    if wait:
        raise AppError(429, "too_many_asks", f"تعداد پرسش‌های این ساعت به سقف رسید. {max(1, wait // 60)} دقیقه دیگر دوباره تلاش کنید.", {"Retry-After": str(wait)})
    ask_limiter.record_failure([key])
    try:
        result = agent.ask(llm, db, user, body.question)
    except InvalidAiOutput:
        raise AppError(502, "ai_invalid_output", "پاسخ معتبری از دستیار دریافت نشد. دوباره تلاش کنید.") from None
    audit.record(db, user_id=user.id, action="ai.ask", entity="ai", before=None, ip=ip,
                 after={"question": body.question[:300], "tools": result["tools_used"], "withheld": result["answer_withheld"]})
    db.commit()
    return result


@router.get("/suggestions", response_model=SuggestionPage)
def list_suggestions(
    status: str | None = None, kind: str | None = None,
    limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0),
    _: User = Depends(use_ai), db: Session = Depends(get_db),
):
    return ai_service.list_suggestions(db, status=status, kind=kind, limit=limit, offset=offset)


@router.post("/suggestions/{suggestion_id}/decide", response_model=SuggestionOut)
def decide(suggestion_id: int, body: DecideIn, actor: User = Depends(use_ai), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    return ai_service.decide(db, actor, ip, suggestion_id, body.decision, body.params)


@router.post("/summary", response_model=SuggestionOut, status_code=201)
def make_summary(user: User = Depends(use_ai), db: Session = Depends(get_db), llm: LLM = Depends(get_llm)):
    """ساخت فوری خلاصهٔ مدیریتی (همان کاری که زمان‌بند هر روز می‌کند)."""
    try:
        suggestion = agent.generate_summary(llm, db, user)
    except InvalidAiOutput:
        raise AppError(502, "ai_invalid_output", "خلاصهٔ معتبری از دستیار دریافت نشد. دوباره تلاش کنید.") from None
    return ai_service.store_suggestion(db, user.id, suggestion, getattr(llm, "model", None))


@router.post("/analyze", response_model=AnalyzeOut)
def analyze(user: User = Depends(use_ai), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    """اجرای تحلیل‌های آماریِ قطعی (بدون مدل زبانی؛ با AI_ENABLED=false هم کار می‌کند).
    اگر داده کافی نباشد پیشنهادی ساخته نمی‌شود و دلیلش در پاسخ است."""
    result = ai_analyses.run_all(db, user.id)
    audit.record(db, user_id=user.id, action="ai.analyze", entity="ai", before=None, ip=ip,
                 after={"created": result["created"], "analyses": {a["name"]: a["status"] for a in result["analyses"]}})
    db.commit()
    return result
