from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=150)
    role_id: int


class UserUpdate(BaseModel):
    """فقط فیلدهای ارسال‌شده تغییر می‌کنند."""

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, max_length=150)
    role_id: int | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


class UserOut(BaseModel):
    id: int
    username: str
    full_name: str | None
    role_id: int
    role_name: str
    is_active: bool
    created_at: datetime
