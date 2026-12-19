from fastapi import APIRouter

from app.modules.auth import router as auth
from app.modules.cart import router as cart
from app.modules.catalog import router as catalog
from app.modules.orders import router as orders
from app.modules.restaurants import router as restaurants
from app.modules.users import router as users

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(restaurants.router)
api_router.include_router(catalog.router)
api_router.include_router(cart.router)
api_router.include_router(orders.router)
