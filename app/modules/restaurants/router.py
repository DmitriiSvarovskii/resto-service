from fastapi import APIRouter

from app.api.dependencies import Session
from app.modules.restaurants.schemas import PublicRestaurant
from app.modules.restaurants.service import get_restaurant

router = APIRouter(tags=["Restaurant"])


@router.get("/restaurant")
async def restaurant(session: Session) -> PublicRestaurant:
    return PublicRestaurant.model_validate(await get_restaurant(session))
