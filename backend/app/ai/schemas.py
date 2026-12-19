"""schema پیشنهاد هوش مصنوعی (بخش ۱۰.۲ spec). خروجی مدل فقط وقتی پذیرفته می‌شود که با این schema معتبر باشد."""
import json
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

Kind = Literal["reorder", "delay_risk", "anomaly", "priority", "summary", "marketing_text"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class InvalidAiOutput(ValueError):
    """خروجی مدل با schema سازگار نیست."""


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity: Annotated[str, StringConstraints(min_length=1, max_length=50)]
    id: int
    metric: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    value: float | int | str


class ProposedAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Annotated[str, StringConstraints(min_length=1, max_length=50)]
    params: dict = Field(default_factory=dict)


class SuggestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Kind
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    reasons: list[Text] = Field(min_length=1, max_length=10)
    evidence: list[EvidenceItem] = Field(min_length=1, max_length=50)
    proposed_action: ProposedAction
    confidence: float = Field(ge=0, le=1)


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_suggestion(raw: str | dict) -> SuggestionIn:
    """متن یا dict خروجی مدل را اعتبارسنجی می‌کند؛ نامعتبر = InvalidAiOutput (هیچ چیزی ذخیره/اجرا نمی‌شود)."""
    try:
        data = json.loads(_FENCE.sub("", raw.strip())) if isinstance(raw, str) else raw
        if not isinstance(data, dict):
            raise InvalidAiOutput("خروجی مدل باید یک شیء JSON باشد.")
        return SuggestionIn.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise InvalidAiOutput("خروجی مدل با ساختار پیشنهاد سازگار نیست.") from exc
