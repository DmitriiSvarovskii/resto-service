from fastapi import APIRouter

from app.api.dependencies import Config, Session
from app.modules.auth.service import AccessToken, TelegramLogin, issue_token, verify_telegram
from app.modules.users.service import login

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/telegram")
async def telegram(data: TelegramLogin, session: Session, config: Config) -> AccessToken:
    user = await login(session, verify_telegram(data.init_data, config))
    return issue_token(user.id, config)
