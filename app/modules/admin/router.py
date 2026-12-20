from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import Session, get_admin
from app.core.errors import AppError
from app.modules.admin import repository as repo
from app.modules.admin import schemas as dto
from app.modules.admin import service
from app.modules.cart import repository as carts
from app.modules.catalog.models import Category, Modifier, ModifierGroup, Product
from app.modules.orders import lifecycle
from app.modules.restaurants.models import Restaurant
from app.modules.restaurants.schemas import PublicSettings
from app.modules.restaurants.zones import supported
from app.modules.users.models import User

Admin = Annotated[User, Depends(get_admin)]


def check_scope(request: Request) -> None:
    if "restaurant_id" in request.query_params:
        raise AppError(422, "VALIDATION_ERROR", "Ресторан определяется сервером")


router = APIRouter(
    prefix="/admin", tags=["Admin"], dependencies=[Depends(get_admin), Depends(check_scope)]
)


async def read_restaurant(session: Session) -> Restaurant:
    return await carts.get_restaurant(session)


async def lock_restaurant(session: Session, actor: Admin) -> Restaurant:
    return await service.writable_restaurant(session, actor)


Current = Annotated[Restaurant, Depends(read_restaurant)]
Locked = Annotated[Restaurant, Depends(lock_restaurant)]


@router.get("/timezones")
async def timezones() -> list[str]:
    return list(supported())


@router.get("/restaurant")
async def restaurant(current: Current) -> dto.AdminRestaurant:
    return dto.AdminRestaurant.model_validate(current)


@router.patch("/restaurant")
async def edit_restaurant(
    data: dto.RestaurantPatch, session: Session, current: Locked
) -> dto.AdminRestaurant:
    row = await service.update_restaurant(session, current, data)
    result = dto.AdminRestaurant.model_validate(row)
    await session.commit()
    return result


@router.get("/settings")
async def settings(current: Current) -> PublicSettings:
    return PublicSettings.model_validate(current.settings)


@router.patch("/settings")
async def edit_settings(
    data: dto.SettingsPatch, session: Session, current: Locked
) -> PublicSettings:
    row = await service.update_settings(session, current.settings, data)
    result = PublicSettings.model_validate(row)
    await session.commit()
    return result


@router.get("/orders")
async def orders(
    session: Session, current: Current, params: Annotated[dto.OrderQuery, Query()]
) -> dto.AdminPage:
    return await repo.orders(session, current.id, params)


@router.get("/orders/{order_id}")
async def order(order_id: UUID, session: Session, current: Current) -> dto.AdminOrder:
    return dto.AdminOrder.model_validate(await repo.order(session, current.id, order_id))


@router.get("/orders/{order_id}/history")
async def history(order_id: UUID, session: Session, current: Current) -> dto.AdminHistory:
    return await repo.history(session, current.id, order_id)


@router.patch("/orders/{order_id}/status")
async def update_status(
    order_id: UUID, data: dto.StatusChange, session: Session, actor: Admin
) -> dto.AdminOrder:
    row = await lifecycle.change_status(
        session, actor.id, order_id, data.status, admin=True, comment=data.reason
    )
    result = dto.AdminOrder.model_validate(row)
    await session.commit()
    return result


@router.get("/categories")
async def categories(
    session: Session,
    current: Current,
    is_active: bool | None = None,
    parent_id: UUID | None = None,
) -> list[dto.CategoryView]:
    rows = await repo.categories(session, current.id, is_active, parent_id)
    return [dto.CategoryView.model_validate(row) for row in rows]


@router.get("/products")
async def products(
    session: Session, current: Current, params: Annotated[dto.ProductQuery, Query()]
) -> dto.ProductPage:
    return await repo.products(session, current.id, params)


@router.get("/modifier-groups")
async def groups(session: Session, current: Current) -> list[dto.GroupView]:
    return [dto.GroupView.model_validate(row) for row in await repo.groups(session, current.id)]


@router.get("/modifiers")
async def modifiers(
    session: Session,
    current: Current,
    modifier_group_id: UUID | None = None,
    is_active: bool | None = None,
    is_available: bool | None = None,
) -> list[dto.ModifierView]:
    rows = await repo.modifiers(session, current.id, modifier_group_id, is_active, is_available)
    return [dto.ModifierView.model_validate(row) for row in rows]


@router.get("/products/{product_id}/modifier-groups")
async def assignments(product_id: UUID, session: Session, current: Current) -> list[dto.GroupView]:
    rows = await repo.groups(session, current.id, product_id)
    return [dto.GroupView.model_validate(row) for row in rows]


@router.put("/products/{product_id}/modifier-groups")
async def replace_assignments(
    product_id: UUID, data: dto.Assignments, session: Session, current: Locked
) -> list[dto.GroupView]:
    rows = await repo.replace_groups(session, current.id, product_id, data.modifier_group_ids)
    result = [dto.GroupView.model_validate(row) for row in rows]
    await session.commit()
    return result


@router.get("/categories/{category_id}")
async def category(category_id: UUID, session: Session, current: Current) -> dto.CategoryView:
    row = await repo.entry(session, current.id, Category, category_id)
    return dto.CategoryView.model_validate(row)


@router.post("/categories", status_code=201)
async def create_category(
    data: dto.CategoryCreate, session: Session, current: Locked
) -> dto.CategoryView:
    row = await service.category(session, current.id, data)
    result = dto.CategoryView.model_validate(row)
    await session.commit()
    return result


@router.patch("/categories/{category_id}")
async def edit_category(
    category_id: UUID, data: dto.CategoryPatch, session: Session, current: Locked
) -> dto.CategoryView:
    row = await service.category(session, current.id, data, category_id)
    result = dto.CategoryView.model_validate(row)
    await session.commit()
    return result


@router.get("/products/{product_id}")
async def product(product_id: UUID, session: Session, current: Current) -> dto.ProductView:
    row = await repo.entry(session, current.id, Product, product_id)
    return dto.ProductView.model_validate(row)


@router.post("/products", status_code=201)
async def create_product(
    data: dto.ProductCreate, session: Session, current: Locked
) -> dto.ProductView:
    row = await service.product(session, current.id, data)
    result = dto.ProductView.model_validate(row)
    await session.commit()
    return result


@router.patch("/products/{product_id}")
async def edit_product(
    product_id: UUID, data: dto.ProductPatch, session: Session, current: Locked
) -> dto.ProductView:
    row = await service.product(session, current.id, data, product_id)
    result = dto.ProductView.model_validate(row)
    await session.commit()
    return result


@router.get("/modifier-groups/{group_id}")
async def group(group_id: UUID, session: Session, current: Current) -> dto.GroupView:
    row = await repo.entry(session, current.id, ModifierGroup, group_id)
    return dto.GroupView.model_validate(row)


@router.post("/modifier-groups", status_code=201)
async def create_group(data: dto.GroupCreate, session: Session, current: Locked) -> dto.GroupView:
    row = await service.group(session, current.id, data)
    result = dto.GroupView.model_validate(row)
    await session.commit()
    return result


@router.patch("/modifier-groups/{group_id}")
async def edit_group(
    group_id: UUID, data: dto.GroupPatch, session: Session, current: Locked
) -> dto.GroupView:
    row = await service.group(session, current.id, data, group_id)
    result = dto.GroupView.model_validate(row)
    await session.commit()
    return result


@router.get("/modifiers/{modifier_id}")
async def modifier(modifier_id: UUID, session: Session, current: Current) -> dto.ModifierView:
    row = await repo.entry(session, current.id, Modifier, modifier_id)
    return dto.ModifierView.model_validate(row)


@router.post("/modifiers", status_code=201)
async def create_modifier(
    data: dto.ModifierCreate, session: Session, current: Locked
) -> dto.ModifierView:
    row = await service.modifier(session, current.id, data)
    result = dto.ModifierView.model_validate(row)
    await session.commit()
    return result


@router.patch("/modifiers/{modifier_id}")
async def edit_modifier(
    modifier_id: UUID, data: dto.ModifierPatch, session: Session, current: Locked
) -> dto.ModifierView:
    row = await service.modifier(session, current.id, data, modifier_id)
    result = dto.ModifierView.model_validate(row)
    await session.commit()
    return result
