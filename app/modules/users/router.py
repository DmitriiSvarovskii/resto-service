from fastapi import APIRouter

from app.api.dependencies import CurrentUser, Session
from app.modules.users.schemas import Profile, ProfileUpdate
from app.modules.users.service import update_phone

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me")
async def profile(user: CurrentUser) -> Profile:
    return Profile.model_validate(user)


@router.patch("/me")
async def update(data: ProfileUpdate, user: CurrentUser, session: Session) -> Profile:
    return Profile.model_validate(await update_phone(session, user, data))
