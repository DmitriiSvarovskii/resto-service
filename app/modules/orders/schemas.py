from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.core.validation import SafeText
from app.modules.cart.schemas import CartView
from app.modules.orders import transitions
from app.modules.orders.models import Fulfillment, Status
from app.modules.restaurants.schemas import (
    Extras,
    Fee,
    GrandTotal,
    Latitude,
    Longitude,
    Rupees,
    Subtotal,
    UnitAmount,
)
from app.modules.users.schemas import ProfileUpdate


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fulfillment_type: Fulfillment
    delivery_area_id: UUID | None = None


class Checkout(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    customer_phone: str = Field(max_length=40)
    customer_comment: SafeText | None = Field(default=None, max_length=500)
    cart_version: int = Field(strict=True, ge=0)
    expected_subtotal: Subtotal
    expected_delivery_fee: Fee
    expected_total: GrandTotal

    @field_validator("customer_phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        return ProfileUpdate(phone=value).phone

    @field_validator("expected_subtotal", "expected_delivery_fee", "expected_total", mode="before")
    @classmethod
    def exact_amount(cls, value: object) -> object:
        if type(value) not in (str, int, Decimal):
            raise ValueError("Send whole rupees as a decimal string or integer")
        return value


class Delivery(Checkout):
    fulfillment_type: Literal[Fulfillment.DELIVERY]
    delivery_area_id: UUID | None = None
    delivery_address: SafeText = Field(min_length=1, max_length=500)
    delivery_latitude: Latitude
    delivery_longitude: Longitude
    courier_comment: SafeText | None = Field(default=None, max_length=500)


class DineIn(Checkout):
    fulfillment_type: Literal[Fulfillment.DINE_IN]
    table_number: SafeText | None = Field(default=None, min_length=1, max_length=20)


class Amounts(BaseModel):
    currency: Literal["INR"]
    fulfillment_type: Fulfillment
    subtotal: Subtotal
    delivery_fee: Fee
    total: GrandTotal


class Preview(Amounts):
    delivery_area_id: UUID | None = None
    cart_version: int
    minimum_delivery_order_amount: Rupees
    can_checkout: bool
    issues: list[str]


class CheckoutDetails(BaseModel):
    cart: CartView
    preview: Preview


class CheckoutError(BaseModel):
    code: str
    message: str
    details: CheckoutDetails | None


class CheckoutConflict(BaseModel):
    error: CheckoutError


class ModifierSnapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    modifier_id: UUID
    modifier_name: str
    modifier_group_name: str
    price_delta: Rupees


class ItemSnapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    product_id: UUID
    product_name: str
    quantity: int
    product_price: Rupees
    modifiers_total: Extras
    unit_total: UnitAmount
    item_total: Subtotal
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
    delivery_area_id: UUID | None
    delivery_area_name: str | None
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

    reason: SafeText | None = Field(default=None, max_length=500)


class HistoryEntry(BaseModel):
    previous_status: Status | None
    new_status: Status
    source: Literal["SYSTEM", "CUSTOMER", "ADMIN"]
    comment: str | None
    created_at: datetime


class History(BaseModel):
    items: list[HistoryEntry]
