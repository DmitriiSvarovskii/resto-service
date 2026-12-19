from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import Session
from app.modules.catalog import service
from app.modules.catalog.schemas import CategoryView, Menu, ProductPage, ProductView
from app.modules.restaurants.service import get_restaurant

router = APIRouter(tags=["Catalog"])


async def restaurant_id(session: Session) -> UUID:
    return (await get_restaurant(session)).id


RestaurantId = Annotated[UUID, Depends(restaurant_id)]


@router.get("/menu")
async def menu(session: Session, restaurant: RestaurantId) -> Menu:
    return await service.menu(session, restaurant)


@router.get("/categories")
async def categories(session: Session, restaurant: RestaurantId) -> list[CategoryView]:
    return await service.categories(session, restaurant)


@router.get("/categories/{category_id}")
async def category(category_id: UUID, session: Session, restaurant: RestaurantId) -> CategoryView:
    return await service.category(session, restaurant, category_id)


@router.get("/products")
async def products(
    session: Session,
    restaurant: RestaurantId,
    category_id: UUID | None = None,
    is_available: bool | None = None,
    page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ProductPage:
    return await service.page_products(
        session, restaurant, category_id, is_available, page, page_size
    )


@router.get("/products/{product_id}")
async def product(product_id: UUID, session: Session, restaurant: RestaurantId) -> ProductView:
    return await service.product(session, restaurant, product_id)
