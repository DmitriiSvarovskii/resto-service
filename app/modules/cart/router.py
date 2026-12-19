from uuid import UUID

from fastapi import APIRouter
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import CurrentUser, Session
from app.modules.cart import service
from app.modules.cart.schemas import AddItem, CartView, ChangeItem

router = APIRouter(prefix="/cart", tags=["Cart"])


async def write(
    session: AsyncSession,
    user_id: UUID,
    data: AddItem | ChangeItem | None = None,
    item_id: UUID | None = None,
) -> CartView:
    result = await service.change(session, user_id, data, item_id)
    await session.commit()
    return result


@router.get("")
async def current_cart(session: Session, user: CurrentUser) -> CartView:
    return await service.read(session, user.id)


@router.post("/items")
async def add(data: AddItem, session: Session, user: CurrentUser) -> CartView:
    return await write(session, user.id, data)


@router.patch("/items/{item_id}")
async def update(item_id: UUID, data: ChangeItem, session: Session, user: CurrentUser) -> CartView:
    return await write(session, user.id, data, item_id)


@router.delete("/items/{item_id}")
async def remove(item_id: UUID, session: Session, user: CurrentUser) -> CartView:
    return await write(session, user.id, item_id=item_id)


@router.delete("")
async def clear(session: Session, user: CurrentUser) -> CartView:
    return await write(session, user.id)
