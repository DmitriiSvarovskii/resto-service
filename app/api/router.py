from fastapi import APIRouter

from app.modules.auth import router as auth
from app.modules.restaurants import router as restaurants
from app.modules.users import router as users

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(restaurants.router)
