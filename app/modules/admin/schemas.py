from typing import Annotated, Any, ClassVar, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    HttpUrl,
    StrictBool,
    computed_field,
    field_validator,
    model_validator,
)

from app.core.validation import Phone, postgres_text
from app.modules.catalog.schemas import ProductPage as CatalogPage
from app.modules.localization.schemas import TranslationChanges, TranslationsView
from app.modules.orders.models import Fulfillment, Status
from app.modules.orders.schemas import Checkout, HistoryEntry, OrderCounts, OrderPage, OrderView
from app.modules.orders.transitions import allowed_transitions
from app.modules.restaurants.hours import Week
from app.modules.restaurants.schemas import (
    Fee,
    Latitude,
    Longitude,
    PublicRestaurant,
    PublicSettings,
    Rupees,
)
from app.modules.restaurants.zones import validate_zone

Name = Annotated[str, Field(min_length=1, max_length=200)]
Description = Annotated[str, Field(max_length=2000)]
Number = Annotated[int, Field(strict=True, ge=0, le=2147483647)]
Positive = Annotated[int, Field(strict=True, gt=0, le=2147483647)]
Price = Annotated[Rupees, BeforeValidator(Checkout.exact_amount)]
ImageURL = Annotated[str, AfterValidator(lambda s: str(HttpUrl(s))), Field(max_length=2048)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*", mode="before")
    @classmethod
    def no_nul(cls, value: object) -> object:
        return postgres_text(value) if isinstance(value, str) else value


class Patch(Input):
    @classmethod
    def json_schema_extra(cls, schema: dict[str, Any]) -> None:
        schema["minProperties"] = 1
        for key, field in schema["properties"].items():
            if key in cls.nullable or "anyOf" not in field:
                continue
            choices = [item for item in field["anyOf"] if item.get("type") != "null"]
            field.pop("default", None)
            if len(choices) == 1:
                field.pop("anyOf")
                field.update(choices[0])
            else:
                field["anyOf"] = choices

    model_config = ConfigDict(json_schema_extra=lambda schema, cls: cls.json_schema_extra(schema))

    nullable: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def supplied_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Empty update")
        for field in self.model_fields_set - self.nullable:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class EntryPatch(Patch):
    translations: TranslationChanges | None = None
    name: Name | None = None
    sort_order: Number | None = None
    is_active: StrictBool | None = None


class CatalogToggle(Input):
    expected_user_id: UUID
    expected_updated_at: AwareDatetime
    expected_value: StrictBool
    value: StrictBool


class CategoryPatch(EntryPatch):
    nullable = frozenset({"parent_id", "description"})
    parent_id: UUID | None = None
    description: Description | None = None


class CategoryCreate(CategoryPatch):
    name: Name


class PhotoUpload(BaseModel):
    photo_token: UUID


class ProductPatch(EntryPatch):
    photo_token: UUID | None = None

    @model_validator(mode="after")
    def one_photo_source(self) -> Self:
        if self.photo_token is not None and "image_url" in self.model_fields_set:
            raise ValueError("Choose one image source")
        return self

    nullable = frozenset({"description", "image_url", "weight"})
    category_id: UUID | None = None
    description: Description | None = None
    price: Price | None = None
    image_url: ImageURL | None = None
    weight: Positive | None = None
    is_available: StrictBool | None = None


class ProductCreate(ProductPatch):
    name: Name
    category_id: UUID
    price: Price


class GroupPatch(EntryPatch):
    nullable = frozenset({"description"})
    description: Description | None = None
    min_selections: Number | None = None
    max_selections: Number | None = None


class GroupCreate(GroupPatch):
    name: Name
    min_selections: Number
    max_selections: Number


class ModifierPatch(EntryPatch):
    price_delta: Price | None = None
    is_available: StrictBool | None = None


class ModifierCreate(ModifierPatch):
    name: Name
    modifier_group_id: UUID
    price_delta: Price


class Assignments(Input):
    modifier_group_ids: list[UUID] = Field(max_length=256, json_schema_extra={"uniqueItems": True})

    @field_validator("modifier_group_ids")
    @classmethod
    def distinct(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("Duplicate group")
        return value


class AreaData(Input):
    id: UUID | None
    name_ru: Name
    name_en: Name
    fee: Annotated[Fee, BeforeValidator(Checkout.exact_amount)]
    is_active: StrictBool
    sort_order: Number


class AdminSettings(PublicSettings):
    delivery_areas: list[AreaData] = Field(default_factory=list)


class AdminRestaurant(PublicRestaurant):
    settings: AdminSettings
    translations: TranslationsView = Field(default_factory=dict)
    timezone: str


class RestaurantPatch(Patch):
    translations: TranslationChanges | None = None
    timezone: Annotated[str, AfterValidator(validate_zone)] | None = None
    nullable = frozenset({"description", "address", "latitude", "longitude", "phone"})
    name: Name | None = None
    description: Description | None = None
    address: str | None = Field(default=None, min_length=1, max_length=500)
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    phone: Phone | None = None


class SettingsPatch(Patch):
    delivery_pricing_mode: Literal["FIXED", "AREA"] | None = None
    delivery_areas: list[AreaData] | None = None
    nullable = frozenset({"working_hours", "average_delivery_time_minutes"})
    working_hours: Week | None = None
    average_delivery_time_minutes: (
        Annotated[int, Field(strict=True, gt=0, le=2147483647)] | None
    ) = None
    accepting_orders: StrictBool | None = None
    delivery_enabled: StrictBool | None = None
    dine_in_enabled: StrictBool | None = None
    delivery_fee: Annotated[Fee, BeforeValidator(Checkout.exact_amount)] | None = None
    minimum_delivery_order_amount: Price | None = None
    cancellation_timeout_seconds: Number | None = None
    max_cart_items: Annotated[int, Field(strict=True, ge=1, le=500)] | None = None
    max_cart_units: Annotated[int, Field(strict=True, ge=1, le=1000)] | None = None


class Entry(BaseModel):
    translations: TranslationsView = Field(default_factory=dict)
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    sort_order: int
    is_active: bool


class CategoryView(Entry):
    updated_at: AwareDatetime
    parent_id: UUID | None
    description: str | None


class ProductView(Entry):
    updated_at: AwareDatetime
    category_id: UUID
    description: str | None
    price: Rupees
    image_url: str | None
    weight: int | None
    is_available: bool


class GroupView(Entry):
    description: str | None
    min_selections: int
    max_selections: int


class ModifierView(Entry):
    modifier_group_id: UUID
    price_delta: Rupees
    is_available: bool


class PageQuery(Input):
    page: int = Field(default=1, ge=1, le=2147483647)
    page_size: int = Field(default=20, ge=1, le=100)


class ProductQuery(PageQuery):
    category_id: UUID | None = None
    is_active: bool | None = None
    is_available: bool | None = None
    search: Name | None = None


class ProductPage(CatalogPage):
    items: list[ProductView]


class OrderQuery(PageQuery):
    active_only: bool = False
    status: Status | None = None
    fulfillment_type: Fulfillment | None = None
    order_number: int | None = Field(default=None, gt=0, le=2**63 - 1)
    date_from: AwareDatetime | None = None
    date_to: AwareDatetime | None = None

    @model_validator(mode="after")
    def dates(self) -> Self:
        if self.active_only and self.status is not None:
            raise ValueError("active_only conflicts with status")
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("Invalid date range")
        return self


class StatusChange(Input):
    status: Status
    reason: str | None = Field(default=None, max_length=500)


class AdminSummary(OrderCounts):
    customer_name: str
    customer_phone: str
    table_number: str | None
    delivery_address: str | None


class AdminPage(OrderPage):
    items: list[AdminSummary]


class AdminOrder(OrderView):
    @computed_field
    @property
    def allowed_transitions(self) -> list[Status]:
        return allowed_transitions(self.status, self.fulfillment_type)


class AdminEvent(HistoryEntry):
    model_config = ConfigDict(from_attributes=True)

    actor_user_id: UUID | None
    actor_name: str | None = None
    actor_telegram_id: int | None = None
    actor_telegram_name: str | None = None


class AdminHistory(BaseModel):
    items: list[AdminEvent]
