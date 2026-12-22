from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.dependencies import Bearer, Config, Session
from app.modules.auth.service import AccessToken, TelegramLogin
from app.modules.orders import staff


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/staff", tags=["Staff order"], dependencies=[Depends(no_store)])


def scope(config: Config, bearer: Bearer) -> staff.Scope:
    if bearer is None:
        raise staff.denied()
    return staff.verify(bearer.credentials, config)


Current = Annotated[staff.Scope, Depends(scope)]


@router.post("/session")
async def login(data: TelegramLogin, session: Session, config: Config) -> AccessToken:
    return await staff.login(session, config, data.init_data)


@router.get("/order")
async def order(session: Session, current: Current) -> staff.Detail:
    return await staff.detail(session, current)


@router.patch("/order/status")
async def update(data: staff.Change, session: Session, current: Current) -> staff.Detail:
    result = await staff.detail(session, current, data)
    await session.commit()
    return result
