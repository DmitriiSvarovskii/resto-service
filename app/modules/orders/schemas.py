from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.modules.orders import transitions
from app.modules.orders.models import Fulfillment, Status
from app.modules.restaurants.schemas import Rubles
from app.modules.users.schemas import ProfileUpdate


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fulfillment_type: Fulfillment


class Checkout(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    customer_phone: str = Field(max_length=40)
    customer_comment: str | None = Field(default=None, max_length=500)
    cart_version: int = Field(strict=True, ge=0)
    expected_subtotal: Rubles
    expected_delivery_fee: Rubles
    expected_total: Rubles

    @field_validator("customer_phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        return ProfileUpdate(phone=value).phone

    @field_validator("expected_subtotal", "expected_delivery_fee", "expected_total", mode="before")
    @classmethod
    def exact_amount(cls, value: object) -> object:
        if type(value) not in (str, int, Decimal):
            raise ValueError("Send whole rubles as a decimal string or integer")
        return value


class Delivery(Checkout):
    fulfillment_type: Literal[Fulfillment.DELIVERY]
    delivery_address: str = Field(min_length=1, max_length=500)
    delivery_latitude: Decimal = Field(ge=-90, le=90)
    delivery_longitude: Decimal = Field(ge=-180, le=180)
    courier_comment: str | None = Field(default=None, max_length=500)


class DineIn(Checkout):
    fulfillment_type: Literal[Fulfillment.DINE_IN]
    table_number: str | None = Field(default=None, min_length=1, max_length=20)


class Amounts(BaseModel):
    currency: str
    fulfillment_type: Fulfillment
    subtotal: Rubles
    delivery_fee: Rubles
    total: Rubles


class Preview(Amounts):
    cart_version: int
    minimum_delivery_order_amount: Rubles
    can_checkout: bool
    issues: list[str]


class ModifierSnapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    modifier_id: UUID
    modifier_name: str
    modifier_group_name: str
    price_delta: Rubles


class ItemSnapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    product_id: UUID
    product_name: str
    quantity: int
    product_price: Rubles
    modifiers_total: Rubles
    unit_total: Rubles
    item_total: Rubles
    modifiers: list[ModifierSnapshot]


class OrderHeader(Amounts):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_number: int
    status: Status
    cancellation_deadline_at: datetime
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def can_cancel(self) -> bool:
        error = transitions.cancellation_error(
            self.status, self.cancellation_deadline_at, transitions.now_utc()
        )
        return error is None


class OrderView(OrderHeader):
    restaurant_id: UUID
    customer_name: str
    customer_phone: str
    customer_comment: str | None
    courier_comment: str | None
    delivery_address: str | None
    delivery_latitude: Decimal | None
    delivery_longitude: Decimal | None
    table_number: str | None
    cancelled_at: datetime | None
    cancellation_reason: str | None
    rejection_reason: str | None
    items: list[ItemSnapshot]


class OrderSummary(OrderHeader):
    total_items: int
    total_units: int


class OrderPage(BaseModel):
    items: list[OrderSummary]
    total: int
    page: int
    page_size: int = Field(ge=1)

    @computed_field
    @property
    def total_pages(self) -> int:
        return (self.total + self.page_size - 1) // self.page_size


class Cancellation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str | None = Field(default=None, max_length=500)


class HistoryEntry(BaseModel):
    previous_status: Status | None
    new_status: Status
    source: Literal["SYSTEM", "CUSTOMER", "ADMIN"]
    comment: str | None
    created_at: datetime


class History(BaseModel):
    items: list[HistoryEntry]
