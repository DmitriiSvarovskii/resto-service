from fastapi import APIRouter

from app.api.dependencies import Session
from app.modules.localization.repository import localize
from app.modules.restaurants.models import Restaurant
from app.modules.restaurants.schemas import PublicRestaurant
from app.modules.restaurants.service import get_restaurant

router = APIRouter(tags=["Restaurant"])


@router.get("/restaurant")
async def restaurant(session: Session) -> PublicRestaurant:
    result = PublicRestaurant.model_validate(await get_restaurant(session))
    await localize(session, result.id, Restaurant, [result])
    return result
