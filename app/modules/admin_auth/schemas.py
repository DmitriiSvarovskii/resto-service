import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, SecretStr, field_validator

from app.core.validation import postgres_text


def normalize_login(value: str) -> str:
    value = value.strip()
    if not re.fullmatch(r"[a-zA-Z0-9._-]{3,64}", value):
        raise ValueError("Invalid login")
    return value.lower()


def validate_password(value: str, minimum: int = 15) -> str:
    if not minimum <= len(value) <= 128:
        raise ValueError("Invalid password length")
    return postgres_text(value)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    login: str
    password: SecretStr

    @field_validator("login")
    @classmethod
    def normalize(cls, value: str) -> str:
        return normalize_login(value)

    @field_validator("password")
    @classmethod
    def password_length(cls, value: SecretStr) -> SecretStr:
        validate_password(value.get_secret_value(), 1)
        return value


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    current_password: SecretStr
    new_password: SecretStr

    @field_validator("current_password")
    @classmethod
    def current(cls, value: SecretStr) -> SecretStr:
        validate_password(value.get_secret_value(), 1)
        return value

    @field_validator("new_password")
    @classmethod
    def new(cls, value: SecretStr) -> SecretStr:
        validate_password(value.get_secret_value())
        return value


class AdminProfile(BaseModel):
    admin_language_code: str | None
    id: UUID
    login: str
    first_name: str
    last_name: str | None
    role: Literal["ADMIN"] = "ADMIN"


class SessionView(BaseModel):
    user: AdminProfile
    access_expires_at: datetime
    session_expires_at: datetime
