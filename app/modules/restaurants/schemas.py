from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, PlainSerializer


def whole_rubles(value: Decimal) -> Decimal:
    if not value.is_finite() or value < 0 or value != value.to_integral_value():
        raise ValueError("Expected non-negative whole rubles")
    return value


Rubles = Annotated[
    Decimal,
    AfterValidator(whole_rubles),
    PlainSerializer(lambda value: format(value, ".0f"), return_type=str, when_used="json"),
]


class PublicSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    cancellation_timeout_seconds: int
    delivery_fee: Rubles
    minimum_delivery_order_amount: Rubles
    max_cart_items: int
    max_cart_units: int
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
