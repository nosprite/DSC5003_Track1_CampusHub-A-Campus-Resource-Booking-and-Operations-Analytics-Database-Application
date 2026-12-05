from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

ResourceKind = Literal["study_room", "meeting_room", "equipment"]
ResourceStatus = Literal["active", "maintenance", "archived"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RegisterInput(StrictModel):
    email: str = Field(min_length=5, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=8, max_length=128)


class LoginInput(StrictModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class ResourceCreate(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    kind: ResourceKind
    location: str = Field(min_length=1, max_length=160)
    capacity: int = Field(ge=1, le=500)
    description: str = Field(default="", max_length=5000)


class ResourceUpdate(StrictModel):
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: ResourceKind | None = None
    location: str | None = Field(default=None, min_length=1, max_length=160)
    capacity: int | None = Field(default=None, ge=1, le=500)
    description: str | None = Field(default=None, max_length=5000)
    status: ResourceStatus | None = None


class TimeRange(StrictModel):
    start_at: datetime
    end_at: datetime

    @field_validator("start_at", "end_at")
    @classmethod
    def timezone_required(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("请使用包含时区的 ISO 8601 时间")
        return value


class BookingCreate(TimeRange):
    resource_id: int = Field(gt=0)
    idempotency_key: str = Field(min_length=8, max_length=128)


class BookingUpdate(TimeRange):
    version: int = Field(ge=1)


class VersionInput(StrictModel):
    version: int | None = Field(default=None, ge=1)


class WaitlistCreate(TimeRange):
    resource_id: int = Field(gt=0)
