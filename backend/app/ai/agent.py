"""حلقهٔ ابزار + اعتبارسنجی خروجی. این ماژول هیچ چیزی در دیتابیس نمی‌نویسد (ذخیره/ممیزی در services/ai.py)."""
import json

from sqlalchemy.orm import Session

from app.ai import grounding, prompts, tools
from app.ai.client import LLM
from app.ai.schemas import InvalidAiOutput, SuggestionIn, parse_suggestion
from app.models import User

MAX_ROUNDS = 5
MAX_QUESTION = 1000
WITHHELD = "پاسخ مدل شامل عددهایی بود که در داده‌های واقعی پیدا نشد، پس نمایش داده نمی‌شود. سؤال را دقیق‌تر بپرسید."


def _run_loop(llm: LLM, db: Session, user: User, messages: list[dict]) -> tuple[str, list[dict]]:
    """تا وقتی مدل ابزار می‌خواهد اجرا می‌کند؛ متن نهایی و خروجی موفق ابزارها را برمی‌گرداند."""
    available = tools.tools_for(db, user)
    schemas = [t.schema() for t in available] or None
    results: list[dict] = []
    for _ in range(MAX_ROUNDS):
        msg = llm.chat(messages, tools=schemas)
        calls = msg.get("tool_calls") or []
        if not calls:
            text = (msg.get("content") or "").strip()
            if not text:
                raise InvalidAiOutput("مدل پاسخ خالی داد.")
            return text, results
        messages.append({"role": "assistant", "content": msg.get("content"), "tool_calls": calls})
        for call in calls:
            fn = call.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                out = {"error": "آرگومان‌ها JSON معتبر نیستند."}
            else:
                out = tools.run_tool(db, user, fn.get("name", ""), args)
            if "error" not in out:
                results.append({"tool": fn.get("name"), **out})
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": json.dumps(out, ensure_ascii=False)})
    raise InvalidAiOutput("مدل در تعداد مجاز مرحله‌ها به پاسخ نرسید.")


def sources_of(results: list[dict]) -> list[dict]:
    return [{"tool": r["tool"], "as_of": r["as_of"], "records": r["records"]} for r in results]


def ask(llm: LLM, db: Session, user: User, question: str) -> dict:
    question = question.strip()
    messages = [{"role": "system", "content": prompts.SYSTEM_ASK}, {"role": "user", "content": question}]
    text, results = _run_loop(llm, db, user, messages)
    bad = grounding.ungrounded_numbers(text, results)
    return {
        "answer": WITHHELD if bad else text, "answer_withheld": bool(bad), "ungrounded_numbers": bad,
        "sources": sources_of(results), "tools_used": sorted({r["tool"] for r in results}),
    }


def verify_evidence(s: SuggestionIn, results: list[dict]) -> None:
    """هر evidence باید به رکوردِ خوانده‌شدهٔ همین گفت‌وگو اشاره کند و هر عدد باید در داده باشد."""
    records = {(r["entity"], r["id"]) for res in results for r in res["records"]}
    known = set()
    for res in results:
        known |= grounding.collect_numbers(res)
    for e in s.evidence:
        if (e.entity, e.id) not in records:
            raise InvalidAiOutput(f"evidence به رکوردی اشاره می‌کند که ابزارها برنگردانده‌اند: {e.entity} {e.id}")
        if not isinstance(e.value, str) and grounding.collect_numbers(e.value) - known:
            raise InvalidAiOutput(f"مقدار evidence در داده‌ها نیست: {e.metric}")
    text = " ".join([s.title, *s.reasons, *[e.value for e in s.evidence if isinstance(e.value, str)]])
    bad = grounding.ungrounded_numbers(text, results)
    if bad:
        raise InvalidAiOutput("عددهای بدون ارجاع به داده در متن پیشنهاد: " + "، ".join(bad))


def generate_summary(llm: LLM, db: Session, user: User) -> SuggestionIn:
    messages = [{"role": "system", "content": prompts.SYSTEM_ASK}, {"role": "user", "content": prompts.SUMMARY_INSTRUCTION}]
    text, results = _run_loop(llm, db, user, messages)
    suggestion = parse_suggestion(text)
    if suggestion.kind != "summary":
        raise InvalidAiOutput("نوع پیشنهاد باید summary باشد.")
    if suggestion.proposed_action.type != "acknowledge":
        raise InvalidAiOutput("خلاصه نباید عملیات تغییردهنده پیشنهاد کند.")
    if not results:
        raise InvalidAiOutput("خلاصه بدون هیچ داده‌ای از ابزارها پذیرفته نمی‌شود.")
    verify_evidence(suggestion, results)
    return suggestion
