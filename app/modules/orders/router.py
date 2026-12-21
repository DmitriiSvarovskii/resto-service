from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Header, Query, Response

from app.api.dependencies import CurrentUser, Session, localized
from app.modules.orders import lifecycle, service
from app.modules.orders.models import Fulfillment, Status
from app.modules.orders.schemas import (
    Cancellation,
    CheckoutConflict,
    Delivery,
    DineIn,
    History,
    OrderPage,
    OrderView,
    Preview,
    PreviewRequest,
)

router = APIRouter(prefix="/orders", tags=["Orders"])


@router.post("/preview", dependencies=[Depends(localized)])
async def preview(data: PreviewRequest, session: Session, user: CurrentUser) -> Preview:
    return await service.preview(session, user.id, data.fulfillment_type, data.delivery_area_id)


@router.post(
    "",
    status_code=201,
    dependencies=[Depends(localized)],
    responses={
        200: {"model": OrderView, "description": "Повтор заказа"},
        409: {"model": CheckoutConflict, "description": "Конфликт ключа или условий заказа"},
    },
)
async def create(
    data: Annotated[Delivery | DineIn, Body(discriminator="fulfillment_type")],
    key: Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[!-~]{1,128}$")],
    session: Session,
    user: CurrentUser,
    response: Response,
) -> OrderView:
    result, created = await service.checkout(session, user, data, key)
    await session.commit()
    if not created:
        response.status_code = 200
    return result


@router.get("/{order_id}")
async def detail(order_id: UUID, session: Session, user: CurrentUser) -> OrderView:
    return await service.detail(session, user.id, order_id)


@router.get("")
async def list_orders(
    session: Session,
    user: CurrentUser,
    status: Status | None = None,
    fulfillment_type: Fulfillment | None = None,
    page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OrderPage:
    return await lifecycle.list_orders(session, user.id, status, fulfillment_type, page, page_size)


@router.get("/{order_id}/history")
async def history(order_id: UUID, session: Session, user: CurrentUser) -> History:
    return await lifecycle.history(session, user.id, order_id)


@router.post("/{order_id}/cancel")
async def cancel(
    order_id: UUID, session: Session, user: CurrentUser, data: Cancellation | None = None
) -> OrderView:
    result = await lifecycle.change_status(
        session,
        user.id,
        order_id,
        Status.CANCELLED,
        admin=False,
        comment=data.reason if data else None,
    )
    await session.commit()
    return result
