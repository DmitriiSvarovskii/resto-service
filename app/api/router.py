from fastapi import APIRouter, Depends

from app.api.dependencies import localized
from app.core.errors import ErrorResponse
from app.modules.admin import router as admin
from app.modules.admin_auth import router as admin_auth
from app.modules.analytics import router as analytics
from app.modules.auth import router as auth
from app.modules.cart import router as cart
from app.modules.catalog import router as catalog
from app.modules.orders import router as orders
from app.modules.orders import staff_router
from app.modules.restaurants import router as restaurants
from app.modules.users import router as users


def errors(*statuses: int) -> dict[int | str, dict[str, object]]:
    return {status: {"model": ErrorResponse} for status in statuses}


api_router = APIRouter(responses=errors(400, 413, 422, 500, 503))
api_router.include_router(auth.router, responses=errors(401, 403))
api_router.include_router(users.router, responses=errors(401, 403))
api_router.include_router(restaurants.router, dependencies=[Depends(localized)])
api_router.include_router(catalog.router, dependencies=[Depends(localized)], responses=errors(404))
api_router.include_router(
    cart.router, dependencies=[Depends(localized)], responses=errors(401, 403, 404, 409)
)
api_router.include_router(orders.router, responses=errors(401, 403, 404, 409))
api_router.include_router(staff_router.router, responses=errors(401, 403, 404, 409))
api_router.include_router(admin_auth.router, responses=errors(401, 403, 415, 429))
api_router.include_router(admin.router, responses=errors(401, 403, 404, 409))
api_router.include_router(analytics.router, responses=errors(401, 403, 409))
