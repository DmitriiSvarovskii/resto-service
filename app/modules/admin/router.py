from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse

from app.api.dependencies import Config, Session, get_admin
from app.core.errors import AppError
from app.modules.admin import broadcasts, notifications, photos, service
from app.modules.admin import repository as repo
from app.modules.admin import schemas as dto
from app.modules.cart import repository as carts
from app.modules.catalog.models import Category, Modifier, ModifierGroup, Product
from app.modules.localization import schemas as languages
from app.modules.localization import service as localization
from app.modules.localization.translations import attach
from app.modules.orders import lifecycle
from app.modules.restaurants.models import Restaurant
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


@router.get("/languages")
async def language_list(session: Session) -> list[languages.LanguageView]:
    return await localization.supported(session)


@router.get("/restaurant/languages")
async def restaurant_languages(session: Session) -> languages.RestaurantLanguages:
    current = await carts.lock_restaurant(session)
    return await localization.settings(session, current)


@router.patch("/restaurant/languages")
async def configure_languages(
    data: languages.LanguageSettings, session: Session, current: Locked
) -> languages.RestaurantLanguages:
    result = await localization.configure(session, current, data)
    await session.commit()
    return result


@router.get("/timezones")
async def timezones() -> list[str]:
    return list(supported())


@router.get("/restaurant")
async def restaurant(session: Session, current: Current) -> dto.AdminRestaurant:
    result = dto.AdminRestaurant.model_validate(current)
    result.settings = await service.settings_view(session, current.settings)
    await attach(session, current.id, Restaurant, [result])
    return result


@router.patch("/restaurant")
async def edit_restaurant(
    data: dto.RestaurantPatch, session: Session, current: Locked
) -> dto.AdminRestaurant:
    row = await service.update_restaurant(session, current, data)
    result = dto.AdminRestaurant.model_validate(row)
    result.settings = await service.settings_view(session, row.settings)
    await attach(session, current.id, Restaurant, [result])
    await session.commit()
    return result


@router.get("/settings")
async def settings(session: Session, current: Current) -> dto.AdminSettings:
    return await service.settings_view(session, current.settings)


@router.patch("/settings")
async def edit_settings(
    data: dto.SettingsPatch, session: Session, current: Locked
) -> dto.AdminSettings:
    result = await service.update_settings(session, current.settings, data)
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
    result = [dto.CategoryView.model_validate(row) for row in rows]
    await attach(session, current.id, Category, result)
    return result


@router.get("/products")
async def products(
    session: Session, current: Current, params: Annotated[dto.ProductQuery, Query()]
) -> dto.ProductPage:
    page = await repo.products(session, current.id, params)
    await attach(session, current.id, Product, page.items)
    return page


@router.get("/modifier-groups")
async def groups(session: Session, current: Current) -> list[dto.GroupView]:
    rows = await repo.groups(session, current.id)
    result = [dto.GroupView.model_validate(row) for row in rows]
    await attach(session, current.id, ModifierGroup, result)
    return result


@router.get("/modifiers")
async def modifiers(
    session: Session,
    current: Current,
    modifier_group_id: UUID | None = None,
    is_active: bool | None = None,
    is_available: bool | None = None,
) -> list[dto.ModifierView]:
    rows = await repo.modifiers(session, current.id, modifier_group_id, is_active, is_available)
    result = [dto.ModifierView.model_validate(row) for row in rows]
    await attach(session, current.id, Modifier, result)
    return result


@router.get("/products/{product_id}/modifier-groups")
async def assignments(product_id: UUID, session: Session, current: Current) -> list[dto.GroupView]:
    rows = await repo.groups(session, current.id, product_id)
    result = [dto.GroupView.model_validate(row) for row in rows]
    await attach(session, current.id, ModifierGroup, result)
    return result


@router.put("/products/{product_id}/modifier-groups")
async def replace_assignments(
    product_id: UUID, data: dto.Assignments, session: Session, current: Locked
) -> list[dto.GroupView]:
    rows = await repo.replace_groups(session, current.id, product_id, data.modifier_group_ids)
    result = [dto.GroupView.model_validate(row) for row in rows]
    await attach(session, current.id, ModifierGroup, result)
    await session.commit()
    return result


@router.get("/categories/{category_id}")
async def category(category_id: UUID, session: Session, current: Current) -> dto.CategoryView:
    row = await repo.entry(session, current.id, Category, category_id)
    result = dto.CategoryView.model_validate(row)
    await attach(session, current.id, Category, [result])
    return result


@router.post("/categories", status_code=201)
async def create_category(
    data: dto.CategoryCreate, session: Session, current: Locked
) -> dto.CategoryView:
    row = await service.category(session, current, data)
    result = dto.CategoryView.model_validate(row)
    await attach(session, current.id, Category, [result])
    await session.commit()
    return result


@router.patch("/categories/{category_id}")
async def edit_category(
    category_id: UUID, data: dto.CategoryPatch, session: Session, current: Locked
) -> dto.CategoryView:
    row = await service.category(session, current, data, category_id)
    result = dto.CategoryView.model_validate(row)
    await attach(session, current.id, Category, [result])
    await session.commit()
    return result


@router.patch("/categories/{category_id}/activity")
async def toggle_category(
    category_id: UUID, data: dto.CatalogToggle, session: Session, current: Locked, actor: Admin
) -> dto.CategoryView:
    row = await service.category(
        session, current, dto.CategoryPatch(is_active=data.value), category_id, toggle=(actor, data)
    )
    result = dto.CategoryView.model_validate(row)
    await attach(session, current.id, Category, [result])
    await session.commit()
    return result


@router.get("/products/{product_id}")
async def product(product_id: UUID, session: Session, current: Current) -> dto.ProductView:
    row = await repo.entry(session, current.id, Product, product_id)
    result = dto.ProductView.model_validate(row)
    await attach(session, current.id, Product, [result])
    return result


@router.post(
    "/product-photos",
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def upload_product_photo(
    request: Request, session: Session, current: Current, actor: Admin
) -> dto.PhotoUpload:
    rid, actor_id = current.id, actor.id
    # No database connection or restaurant lock during streaming and compression.
    await session.rollback()
    token = await photos.upload(request, rid, actor_id)
    return dto.PhotoUpload(photo_token=token)


@router.post("/products", status_code=201)
async def create_product(
    data: dto.ProductCreate, session: Session, current: Locked, actor: Admin, config: Config
) -> dto.ProductView:
    row, previous = await service.product(session, current, data)
    result = dto.ProductView.model_validate(row)
    await attach(session, current.id, Product, [result])
    await photos.commit_product(
        session, config.media_root, actor.id, row, previous, data.photo_token
    )
    result.image_url = row.image_url
    result.updated_at = row.updated_at
    return result


@router.patch("/products/{product_id}/availability")
async def toggle_product(
    product_id: UUID, data: dto.CatalogToggle, session: Session, current: Locked, actor: Admin
) -> dto.ProductView:
    row, _ = await service.product(
        session,
        current,
        dto.ProductPatch(is_available=data.value),
        product_id,
        toggle=(actor, data),
    )
    result = dto.ProductView.model_validate(row)
    await attach(session, current.id, Product, [result])
    await session.commit()
    return result


@router.patch("/products/{product_id}")
async def edit_product(
    product_id: UUID,
    data: dto.ProductPatch,
    session: Session,
    current: Locked,
    actor: Admin,
    config: Config,
) -> dto.ProductView:
    row, previous = await service.product(session, current, data, product_id)
    result = dto.ProductView.model_validate(row)
    await attach(session, current.id, Product, [result])
    await photos.commit_product(
        session, config.media_root, actor.id, row, previous, data.photo_token
    )
    result.image_url = row.image_url
    result.updated_at = row.updated_at
    return result


@router.get("/modifier-groups/{group_id}")
async def group(group_id: UUID, session: Session, current: Current) -> dto.GroupView:
    row = await repo.entry(session, current.id, ModifierGroup, group_id)
    result = dto.GroupView.model_validate(row)
    await attach(session, current.id, ModifierGroup, [result])
    return result


@router.post("/modifier-groups", status_code=201)
async def create_group(data: dto.GroupCreate, session: Session, current: Locked) -> dto.GroupView:
    row = await service.group(session, current, data)
    result = dto.GroupView.model_validate(row)
    await attach(session, current.id, ModifierGroup, [result])
    await session.commit()
    return result


@router.patch("/modifier-groups/{group_id}")
async def edit_group(
    group_id: UUID, data: dto.GroupPatch, session: Session, current: Locked
) -> dto.GroupView:
    row = await service.group(session, current, data, group_id)
    result = dto.GroupView.model_validate(row)
    await attach(session, current.id, ModifierGroup, [result])
    await session.commit()
    return result


@router.get("/modifiers/{modifier_id}")
async def modifier(modifier_id: UUID, session: Session, current: Current) -> dto.ModifierView:
    row = await repo.entry(session, current.id, Modifier, modifier_id)
    result = dto.ModifierView.model_validate(row)
    await attach(session, current.id, Modifier, [result])
    return result


@router.post("/modifiers", status_code=201)
async def create_modifier(
    data: dto.ModifierCreate, session: Session, current: Locked
) -> dto.ModifierView:
    row = await service.modifier(session, current, data)
    result = dto.ModifierView.model_validate(row)
    await attach(session, current.id, Modifier, [result])
    await session.commit()
    return result


@router.patch("/modifiers/{modifier_id}")
async def edit_modifier(
    modifier_id: UUID, data: dto.ModifierPatch, session: Session, current: Locked
) -> dto.ModifierView:
    row = await service.modifier(session, current, data, modifier_id)
    result = dto.ModifierView.model_validate(row)
    await attach(session, current.id, Modifier, [result])
    await session.commit()
    return result


@router.get("/notifications")
async def notifications_view(session: Session, current: Current) -> notifications.View:
    return notifications.view(await notifications.load(session, current.id))


@router.put("/notifications")
async def notifications_update(
    data: notifications.Update, session: Session, current: Locked, config: Config
) -> notifications.View:
    return await notifications.save(session, current.id, data, config)


@router.post("/notifications/check", status_code=204, response_model=None)
async def notifications_check(
    data: notifications.Probe, session: Session, current: Locked, config: Config
) -> None:
    await notifications.diagnostic(session, current.id, data, config)


@router.post("/notifications/test", status_code=204, response_model=None)
async def notifications_test(
    data: notifications.TestMessage, session: Session, current: Locked, config: Config
) -> None:
    await notifications.diagnostic(session, current.id, data, config)


@router.get("/broadcasts")
async def broadcast_list(session: Session, current: Current) -> dict[str, object]:
    return await broadcasts.overview(session, current)


@router.get("/broadcasts/history")
async def broadcast_history(
    session: Session,
    current: Current,
    page: Annotated[int, Query(ge=0, le=1000000)] = 0,
) -> list[dict[str, object]]:
    return await broadcasts.history(session, current.id, page)


@router.get("/broadcasts/{uid}/photo")
async def broadcast_photo(
    uid: UUID, session: Session, current: Current, config: Config
) -> FileResponse:
    row = await broadcasts.find(session, current.id, uid)
    path = broadcasts.image_path(config.media_root, row)
    if not path.is_file():
        raise AppError(404, "BROADCAST_MISSING", "Фотография недоступна")
    return FileResponse(
        path, media_type="image/webp", headers={"Cache-Control": "private, no-store"}
    )


@router.put("/broadcasts/{uid}", status_code=204, response_model=None)
async def save_broadcast(
    uid: UUID,
    data: broadcasts.Draft,
    session: Session,
    current: Locked,
    actor: Admin,
    config: Config,
) -> None:
    await broadcasts.save(session, current.id, uid, actor.id, config.media_root, data)


@router.delete("/broadcasts/{uid}", status_code=204, response_model=None)
async def delete_broadcast(
    uid: UUID,
    revision: int,
    session: Session,
    current: Locked,
    config: Config,
) -> None:
    await broadcasts.remove(session, current.id, uid, revision, config.media_root)


@router.post("/broadcasts/{uid}/send", status_code=202)
async def send_broadcast(
    uid: UUID,
    data: broadcasts.Manual,
    session: Session,
    current: Locked,
) -> dict[str, bool]:
    await broadcasts.manual(session, current.id, uid, data)
    return {"queued": True}
