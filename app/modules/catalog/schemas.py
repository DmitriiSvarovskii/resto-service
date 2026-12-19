from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.modules.restaurants.schemas import Rubles


class Item(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str


class CategoryView(Item):
    parent_id: UUID | None
    description: str | None
    image_url: str | None


class ModifierView(Item):
    price_delta: Rubles
    is_available: bool


class GroupView(Item):
    description: str | None
    min_selections: int
    max_selections: int
    modifiers: list[ModifierView] = Field(default_factory=list)


class ProductView(Item):
    category_id: UUID
    description: str | None
    image_url: str | None
    weight: int | None
    price: Rubles
    is_available: bool
    modifier_groups: list[GroupView] = Field(default_factory=list)


class MenuCategory(CategoryView):
    children: list["MenuCategory"] = Field(default_factory=list)
    products: list[ProductView] = Field(default_factory=list)


class Menu(BaseModel):
    categories: list[MenuCategory]


class ProductPage(BaseModel):
    items: list[ProductView]
    total: int
    page: int
    page_size: int = Field(ge=1)

    @computed_field
    @property
    def total_pages(self) -> int:
        return (self.total + self.page_size - 1) // self.page_size
