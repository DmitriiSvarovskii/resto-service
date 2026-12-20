"""Manage administrative access from a trusted interactive terminal."""

import argparse
import asyncio
import sys
import warnings
from getpass import GetPassWarning, getpass
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.validation import postgres_text
from app.db.session import build_engine
from app.modules.admin_auth.accounts import administrators, manage
from app.modules.admin_auth.repository import cleanup
from app.modules.admin_auth.schemas import normalize_login, validate_password
from app.modules.admin_auth.security import hasher

OPERATIONS = (
    "create-first",
    "create",
    "attach",
    "reset-password",
    "list",
    "deactivate",
    "activate",
    "revoke-sessions",
    "cleanup",
)


def name(prompt: str) -> str:
    value = postgres_text(input(prompt).strip())
    if len(value) > 256:
        raise ValueError("Name too long")
    return value


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=OPERATIONS)
    operation = parser.parse_args().operation
    config = Settings.for_write()
    database = config.connection_url().database
    if operation != "cleanup" and not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise SystemExit("Interactive terminal required")
    uid = None
    login = first = last = encoded = None
    if operation not in {"cleanup", "list"}:
        print(f"Environment {config.app_env}, database {database}")
        if operation in {"create-first", "create"}:
            first = name("First name: ")
            last = name("Last name (optional): ") or None
        else:
            uid = UUID(input("Verified administrator UUID: ").strip())
        if operation in {"create-first", "create", "attach"}:
            login = normalize_login(input("Login: "))
        if operation in {"create-first", "create", "attach", "reset-password"}:
            with warnings.catch_warnings():
                warnings.simplefilter("error", GetPassWarning)
                password = validate_password(getpass("New password: "))
                if password != getpass("Repeat password: "):
                    raise SystemExit("Passwords do not match")
            encoded = await asyncio.to_thread(hasher.hash, password)
            del password
        if input(f"{operation} {uid or login}. Type YES: ") != "YES":
            raise SystemExit("Cancelled")

    engine = build_engine(config)
    try:
        async with AsyncSession(engine) as db, db.begin():
            if operation == "list":
                for key, identifier, active in await administrators(db):
                    print(key, identifier or "(not attached)", "active" if active else "inactive")
                return
            if operation == "cleanup":
                sessions, limits = await cleanup(db)
                result = f"Expired sessions: {sessions}. Old limits: {limits}."
            else:
                key = await manage(
                    db,
                    operation,
                    uid=uid,
                    login=login,
                    first_name=first,
                    last_name=last,
                    encoded=encoded,
                )
                result = f"Completed {operation} for {key}"
        print(result)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except IntegrityError:
        raise SystemExit("Conflict: check login uniqueness and database constraints") from None
    except (GetPassWarning, EOFError, KeyboardInterrupt):
        raise SystemExit("Secure input cancelled") from None
    except ValueError as exc:
        if str(exc).startswith(("Cannot deactivate", "Administrator exists", "Use create-first")):
            raise SystemExit(str(exc)) from None
        raise SystemExit("Invalid input, account state or configuration") from None
    except Exception:
        raise SystemExit("Operation failed. Check database and configuration.") from None
