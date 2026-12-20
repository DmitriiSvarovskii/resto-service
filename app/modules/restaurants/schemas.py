from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    WithJsonSchema,
)

Latitude = Annotated[Decimal, Field(ge=-90, le=90)]
Longitude = Annotated[Decimal, Field(ge=-180, le=180)]


def whole_rubles(value: Decimal, maximum: int = 1_000_000) -> Decimal:
    if not value.is_finite() or not 0 <= value <= maximum or value != value.to_integral_value():
        raise ValueError("Expected whole rubles within the allowed range")
    return Decimal(int(value))


def money_input(maximum: int) -> WithJsonSchema:
    return WithJsonSchema(
        {
            "description": f"Целые рубли от 0 до {maximum}. В JSON предпочтительна строка.",
            "anyOf": [
                {"type": "integer", "minimum": 0, "maximum": maximum},
                {"type": "string", "format": "whole-rubles", "examples": ["100"]},
            ],
        },
        mode="validation",
    )


def money_output(maximum: int) -> WithJsonSchema:
    return WithJsonSchema(
        {"type": "string", "pattern": "^[0-9]+$", "description": f"Рубли от 0 до {maximum}"},
        mode="serialization",
    )


_as_string = PlainSerializer(str, return_type=str, when_used="json")
Rubles = Annotated[
    Decimal,
    AfterValidator(lambda value: whole_rubles(value, 1_000_000)),
    _as_string,
    money_input(1_000_000),
    money_output(1_000_000),
]
Fee = Annotated[
    Decimal,
    AfterValidator(lambda value: whole_rubles(value, 100_000)),
    _as_string,
    money_input(100_000),
    money_output(100_000),
]
Extras = Annotated[
    Decimal,
    AfterValidator(lambda value: whole_rubles(value, 256_000_000)),
    _as_string,
    money_input(256_000_000),
    money_output(256_000_000),
]
UnitAmount = Annotated[
    Decimal,
    AfterValidator(lambda value: whole_rubles(value, 257_000_000)),
    _as_string,
    money_input(257_000_000),
    money_output(257_000_000),
]
Subtotal = Annotated[
    Decimal,
    AfterValidator(lambda value: whole_rubles(value, 257_000_000_000)),
    _as_string,
    money_input(257_000_000_000),
    money_output(257_000_000_000),
]
GrandTotal = Annotated[
    Decimal,
    AfterValidator(lambda value: whole_rubles(value, 257_000_100_000)),
    _as_string,
    money_input(257_000_100_000),
    money_output(257_000_100_000),
]


class PublicSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    cancellation_timeout_seconds: int
    delivery_fee: Fee
    minimum_delivery_order_amount: Rubles
    max_cart_items: int = Field(ge=1, le=500)
    max_cart_units: int = Field(ge=1, le=1000)
    accepting_orders: bool
    delivery_enabled: bool
    dine_in_enabled: bool


class PublicRestaurant(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    address: str | None
    latitude: Decimal | None
    longitude: Decimal | None
    phone: str | None
    currency: str
    is_active: bool
    settings: PublicSettings
