from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import Session, get_admin
from app.core.errors import AppError
from app.modules.admin.router import Current, check_scope
from app.modules.analytics import schemas, service

router = APIRouter(
    prefix="/admin/analytics",
    tags=["Admin analytics"],
    dependencies=[Depends(get_admin), Depends(check_scope)],
)


@router.get("/period")
async def period(
    session: Session, current: Current, params: Annotated[schemas.QueryParams, Query()]
) -> schemas.Period:
    return await service.period(session, current, params)


@router.get("/live")
async def live(request: Request, session: Session, current: Current) -> schemas.Live:
    if request.query_params:
        raise AppError(422, "VALIDATION_ERROR", "Оперативная сводка не принимает фильтры")
    return await service.live(session, current)
