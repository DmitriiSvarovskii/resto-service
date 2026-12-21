from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    WithJsonSchema,
)

from app.modules.restaurants.hours import HoursStatus, Week

Latitude = Annotated[Decimal, Field(ge=-90, le=90)]
Longitude = Annotated[Decimal, Field(ge=-180, le=180)]


def whole_rupees(value: Decimal, maximum: int = 1_000_000) -> Decimal:
    if not value.is_finite() or not 0 <= value <= maximum or value != value.to_integral_value():
        raise ValueError("Expected whole rupees within the allowed range")
    return Decimal(int(value))


def money_input(maximum: int) -> WithJsonSchema:
    return WithJsonSchema(
        {
            "description": f"Целые рупии от 0 до {maximum}. В JSON предпочтительна строка.",
            "anyOf": [
                {"type": "integer", "minimum": 0, "maximum": maximum},
                {"type": "string", "format": "whole-rupees", "examples": ["100"]},
            ],
        },
        mode="validation",
    )


def money_output(maximum: int) -> WithJsonSchema:
    return WithJsonSchema(
        {"type": "string", "pattern": "^[0-9]+$", "description": f"Рупии от 0 до {maximum}"},
        mode="serialization",
    )


_as_string = PlainSerializer(str, return_type=str, when_used="json")
Rupees = Annotated[
    Decimal,
    AfterValidator(lambda value: whole_rupees(value, 1_000_000)),
    _as_string,
    money_input(1_000_000),
    money_output(1_000_000),
]
# Compatibility for existing imports. Both names validate whole INR amounts.
Rubles = Rupees
Fee = Annotated[
    Decimal,
    AfterValidator(lambda value: whole_rupees(value, 100_000)),
    _as_string,
    money_input(100_000),
    money_output(100_000),
]
Extras = Annotated[
    Decimal,
    AfterValidator(lambda value: whole_rupees(value, 256_000_000)),
    _as_string,
    money_input(256_000_000),
    money_output(256_000_000),
]
UnitAmount = Annotated[
    Decimal,
    AfterValidator(lambda value: whole_rupees(value, 257_000_000)),
    _as_string,
    money_input(257_000_000),
    money_output(257_000_000),
]
Subtotal = Annotated[
    Decimal,
    AfterValidator(lambda value: whole_rupees(value, 257_000_000_000)),
    _as_string,
    money_input(257_000_000_000),
    money_output(257_000_000_000),
]
GrandTotal = Annotated[
    Decimal,
    AfterValidator(lambda value: whole_rupees(value, 257_000_100_000)),
    _as_string,
    money_input(257_000_100_000),
    money_output(257_000_100_000),
]


class AreaView(BaseModel):
    id: UUID
    name: str
    fee: Fee


class PublicSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    cancellation_timeout_seconds: int
    delivery_pricing_mode: Literal["FIXED", "AREA"]
    delivery_fee: Fee
    minimum_delivery_order_amount: Rupees
    max_cart_items: int = Field(ge=1, le=500)
    max_cart_units: int = Field(ge=1, le=1000)
    working_hours: Week | None = None
    average_delivery_time_minutes: int | None = None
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
    currency: Literal["INR"]
    is_active: bool
    settings: PublicSettings


class RestaurantInfo(PublicRestaurant):
    delivery_areas: list[AreaView] = Field(default_factory=list)
    timezone: str
    hours_status: HoursStatus | None = None
