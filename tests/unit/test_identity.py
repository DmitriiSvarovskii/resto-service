import time
from collections.abc import Callable
from decimal import Decimal
from uuid import uuid4

import jwt
import pytest
from httpx import AsyncClient
from pydantic import TypeAdapter, ValidationError

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.auth.service import issue_token, verify_telegram, verify_token
from app.modules.restaurants.schemas import Rubles
from app.modules.users.schemas import ProfileUpdate


def test_signature(settings: Settings, signed: Callable[..., str]) -> None:
    raw = signed()
    assert verify_telegram(raw, settings).telegram_id == 1
    for bad in [raw.replace("Test", "Fake"), raw + "&user=other", "hash=bad", raw + "a"]:
        with pytest.raises(AppError) as error:
            verify_telegram(bad, settings)
        assert error.value.status == 401


def test_dates(settings: Settings, signed: Callable[..., str]) -> None:
    now = int(time.time())
    for date in ["", "-1", "invalid", "1.5", str(now + 60), str(now - 301)]:
        with pytest.raises(AppError):
            verify_telegram(signed(date=date), settings)


def test_jwt(settings: Settings) -> None:
    uid = uuid4()
    token = issue_token(uid, settings).access_token
    assert verify_token(token, settings) == uid
    expired = jwt.encode(
        {"sub": str(uid), "exp": 2, "iat": 1}, settings.jwt_secret_key.get_secret_value()
    )
    for bad in [expired, "bad", token + "invalid"]:
        with pytest.raises(AppError):
            verify_token(bad, settings)


async def test_anonymous(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/users/me")).status_code == 401


def test_phone() -> None:
    assert ProfileUpdate(phone="+1 (202) 555-0123").phone == "+12025550123"
    for phone in ["123", "+1", "+1 202 555 0123 ext 123"]:
        with pytest.raises(ValidationError):
            ProfileUpdate(phone=phone)


def test_money() -> None:
    adapter = TypeAdapter(Rubles)
    assert adapter.validate_python("200") == Decimal(200)
    for value in ["10.01", "-1", "Infinity", "NaN", Decimal("0.001")]:
        with pytest.raises(ValidationError):
            adapter.validate_python(value)
