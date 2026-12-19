from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.restaurants.schemas import Rubles

Quantity = Annotated[int, Field(strict=True, gt=0)]


class AddItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: UUID
    quantity: Quantity = 1
    modifier_ids: list[UUID] = Field(default_factory=list)


class ChangeItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: Quantity | None = None
    modifier_ids: list[UUID] | None = None

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, field) is None for field in self.model_fields_set
        ):
            raise ValueError("Provide quantity or modifier_ids without nulls")
        return self


class SelectedModifier(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    price_delta: Rubles


class ItemView(BaseModel):
    id: UUID
    product_id: UUID
    product_name: str
    image_url: str | None
    quantity: int
    product_price: Rubles
    selected_modifiers: list[SelectedModifier]
    modifiers_total: Rubles
    unit_total: Rubles
    previous_unit_total: Rubles | None
    item_total: Rubles
    is_available: bool
    issues: list[str]


class CartView(BaseModel):
    id: UUID | None
    restaurant_id: UUID
    currency: str
    version: int
    items: list[ItemView]
    total_items: int
    total_units: int
    subtotal: Rubles
    can_checkout: bool
    issues: list[str]
    updated_at: datetime | None
