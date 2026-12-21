from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.restaurants.schemas import Extras, Rupees, Subtotal, UnitAmount

Quantity = Annotated[int, Field(strict=True, gt=0, le=1000)]
Selection = Annotated[list[UUID], Field(max_length=256, json_schema_extra={"uniqueItems": True})]


class AddItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: UUID
    quantity: Quantity = 1
    modifier_ids: Selection = Field(default_factory=list)


class ChangeItem(BaseModel):
    quantity: Quantity | None = None
    modifier_ids: Selection | None = None

    @staticmethod
    def patch_schema(schema: dict) -> None:
        schema["minProperties"] = 1
        for field in schema["properties"].values():
            field.pop("default", None)
            if "anyOf" in field:
                field.update(field.pop("anyOf")[0])

    model_config = ConfigDict(extra="forbid", json_schema_extra=patch_schema)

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
    price_delta: Rupees


class ItemView(BaseModel):
    id: UUID
    product_id: UUID
    product_name: str
    image_url: str | None
    quantity: int
    product_price: Rupees
    selected_modifiers: list[SelectedModifier]
    modifiers_total: Extras
    unit_total: UnitAmount
    previous_unit_total: UnitAmount | None
    item_total: Subtotal
    is_available: bool
    issues: list[str]


class CartView(BaseModel):
    id: UUID | None
    restaurant_id: UUID
    currency: Literal["INR"]
    version: int
    items: list[ItemView]
    total_items: int
    total_units: int
    subtotal: Subtotal
    can_checkout: bool
    issues: list[str]
    updated_at: datetime | None
