from pydantic import BaseModel, ConfigDict, Field

NAME_PATTERN = r"^[a-z][a-z0-9_]*$"


class RoleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=50, pattern=NAME_PATTERN)
    description: str | None = Field(default=None, max_length=200)
    permissions: list[str] = Field(default_factory=list)


class RoleUpdate(BaseModel):
    """فقط فیلدهای ارسال‌شده تغییر می‌کنند؛ permissions کل فهرست جدید است."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=50, pattern=NAME_PATTERN)
    description: str | None = Field(default=None, max_length=200)
    permissions: list[str] | None = None


class RoleOut(BaseModel):
    id: int
    name: str
    description: str | None
    permissions: list[str]
    is_system: bool


class PermissionOut(BaseModel):
    code: str
    description: str | None

    model_config = ConfigDict(from_attributes=True)
