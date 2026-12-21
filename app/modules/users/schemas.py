from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.validation import Phone, SafeText
from app.modules.users.models import Role


class TelegramUser(BaseModel):
    telegram_id: int = Field(alias="id", strict=True, gt=0, lt=2**63)
    first_name: SafeText = Field(min_length=1, max_length=256)
    last_name: SafeText | None = Field(default=None, max_length=256)
    username: SafeText | None = Field(default=None, max_length=64)


class Profile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    telegram_id: int
    first_name: str
    last_name: str | None
    username: str | None
    phone: str | None
    role: Role
    is_active: bool
    client_language_code: str | None


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone: Phone
