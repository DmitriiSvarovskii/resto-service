from fastapi import APIRouter

from app.api.dependencies import Session
from app.modules.localization.repository import localize
from app.modules.restaurants.areas import available
from app.modules.restaurants.hours import status
from app.modules.restaurants.models import Restaurant
from app.modules.restaurants.schemas import RestaurantInfo
from app.modules.restaurants.service import get_restaurant

router = APIRouter(tags=["Restaurant"])


@router.get("/restaurant")
async def restaurant(session: Session) -> RestaurantInfo:
    result = RestaurantInfo.model_validate(await get_restaurant(session))
    await localize(session, result.id, Restaurant, [result])
    result.hours_status = status(result.settings.working_hours, result.timezone)
    if result.settings.delivery_enabled and result.settings.delivery_pricing_mode == "AREA":
        result.delivery_areas = await available(session, result.id)
        if result.delivery_areas:
            result.settings.delivery_fee = min(area.fee for area in result.delivery_areas)
    return result
