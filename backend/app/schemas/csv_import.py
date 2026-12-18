from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Kind = Literal["materials", "products", "bom", "customers", "suppliers"]


class ImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    csv: str = Field(min_length=1, max_length=1_500_000)
    dry_run: bool = True


class RowMessage(BaseModel):
    row: int
    message: str


class ImportOut(BaseModel):
    kind: str
    dry_run: bool
    applied: bool
    total_rows: int
    created: int
    skipped: int
    errors: list[RowMessage]
    skipped_rows: list[RowMessage]


class ColumnInfo(BaseModel):
    name: str
    required: bool
    hint: str


class TemplateOut(BaseModel):
    kind: str
    csv: str
    columns: list[ColumnInfo]
