from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.admin_auth import repository
from app.modules.admin_auth.models import Credential
from app.modules.admin_auth.schemas import normalize_login
from app.modules.users.models import Role, User


async def administrators(db: AsyncSession) -> list[tuple[UUID, str | None, bool]]:
    query = (
        select(User.id, Credential.login, User.is_active)
        .outerjoin(Credential, Credential.user_id == User.id)
        .where(User.role == Role.ADMIN)
        .order_by(User.id)
    )
    return list((await db.execute(query)).tuples())


async def manage(
    db: AsyncSession,
    operation: str,
    *,
    uid: UUID | None = None,
    login: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    encoded: str | None = None,
) -> UUID:
    """Trusted CLI only. Caller owns the transaction and interactive confirmation."""
    await db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
    rows = await administrators(db)
    available = {key for key, name, active in rows if active and name}
    if operation in {"create-first", "create"}:
        if operation == "create-first" and rows:
            raise ValueError("Administrator exists. Check list and attach credentials.")
        if operation == "create" and not rows:
            raise ValueError("Use create-first")
        if not first_name or not first_name.strip():
            raise ValueError("First name required")
        user = User(first_name=first_name, last_name=last_name, role=Role.ADMIN)
        db.add(user)
        await db.flush()
    else:
        if uid is None:
            raise ValueError("Select administrator by UUID")
        user = await db.get(User, uid, with_for_update=True, populate_existing=True)
        if user is None or user.role != Role.ADMIN:
            raise ValueError("Administrator not found")

    credential = await db.get(Credential, user.id, with_for_update=True, populate_existing=True)
    if operation in {"create-first", "create", "attach"}:
        if credential or not user.is_active or not encoded or not login:
            raise ValueError("Active administrator without credentials required")
        db.add(Credential(user_id=user.id, login=normalize_login(login), password_hash=encoded))
    elif operation == "reset-password":
        if not credential or not encoded:
            raise ValueError("Credentials required")
        await repository.reset(db, credential, encoded)
    elif operation == "deactivate":
        if user.id in available and len(available) == 1:
            raise ValueError("Cannot deactivate the last active password administrator")
        user.is_active = False
    elif operation == "activate":
        user.is_active = True
    elif operation == "revoke-sessions":
        await repository.revoke(db, user.id, "operator")
    else:
        raise ValueError("Unknown operation")
    await db.flush()
    return user.id
