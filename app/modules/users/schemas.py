import re
from uuid import UUID

import phonenumbers
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.validation import SafeText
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

    phone: str = Field(max_length=40)

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        if not re.fullmatch(r"\+[0-9 ()-]+", value.strip()):
            raise ValueError("International number required")
        try:
            number = phonenumbers.parse(value.strip(), None)
        except phonenumbers.NumberParseException:
            raise ValueError("Invalid phone") from None
        if not phonenumbers.is_valid_number(number):
            raise ValueError("Invalid phone")
        return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
