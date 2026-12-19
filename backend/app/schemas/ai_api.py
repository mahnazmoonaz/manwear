from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=2, max_length=1000)


class SourceOut(BaseModel):
    tool: str
    as_of: str
    records: list[dict]


class AskOut(BaseModel):
    answer: str
    answer_withheld: bool
    ungrounded_numbers: list[str]
    sources: list[SourceOut]
    tools_used: list[str]


class StatusOut(BaseModel):
    enabled: bool
    model: str | None


class SuggestionOut(BaseModel):
    id: int
    kind: str
    status: str
    payload: dict
    evidence: list | dict | None
    model: str | None
    created_at: datetime
    decided_by: int | None
    decided_at: datetime | None


class SuggestionPage(BaseModel):
    items: list[SuggestionOut]
    total: int
    limit: int
    offset: int


class DecideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject", "modify"]
    params: dict | None = None


class AnalysisItem(BaseModel):
    name: str
    label: str
    status: Literal["ok", "insufficient_data", "error"]
    created: int
    reason: str | None


class AnalyzeOut(BaseModel):
    created: int
    analyses: list[AnalysisItem]
