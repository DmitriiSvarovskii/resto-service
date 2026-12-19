from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Header, Response

from app.api.dependencies import CurrentUser, Session
from app.modules.orders import service
from app.modules.orders.schemas import Delivery, DineIn, OrderView, Preview, PreviewRequest

router = APIRouter(prefix="/orders", tags=["Orders"])


@router.post("/preview")
async def preview(data: PreviewRequest, session: Session, user: CurrentUser) -> Preview:
    return await service.preview(session, user.id, data.fulfillment_type)


@router.post("", status_code=201, responses={200: {"model": OrderView}})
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
