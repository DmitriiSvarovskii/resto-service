import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.exceptions import HTTPException

logger = logging.getLogger(__name__)


class Error(BaseModel):
    code: str
    message: str
    details: dict[str, object] | None = None


class ErrorResponse(BaseModel):
    error: Error


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(code)
        self.status = status
        self.retry_after: int | None = None
        self.error = Error(code=code, message=message)


def register_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def application_error(request: Request, exc: AppError) -> JSONResponse:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else {}
        if exc.error.details and "cart" in exc.error.details:
            headers["Vary"] = "Accept-Language"
        return JSONResponse(
            ErrorResponse(error=exc.error).model_dump(), status_code=exc.status, headers=headers
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        error = Error(code=f"HTTP_{exc.status_code}", message="Ошибка HTTP")
        return JSONResponse(
            ErrorResponse(error=error).model_dump(),
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        error = Error(code="VALIDATION_ERROR", message="Некорректные данные запроса")
        return JSONResponse(ErrorResponse(error=error).model_dump(), status_code=422)

    @app.exception_handler(DBAPIError)
    async def database_error(request: Request, exc: DBAPIError) -> JSONResponse:
        if getattr(exc.orig, "sqlstate", None) == "55P03":
            error = Error(code="DATABASE_BUSY", message="База данных занята")
            return JSONResponse(ErrorResponse(error=error).model_dump(), status_code=503)
        if isinstance(exc, OperationalError) or exc.connection_invalidated:
            return await connection_error(request, exc)
        return await unexpected_error(request, exc)

    @app.exception_handler(PoolTimeout)
    @app.exception_handler(ConnectionError)
    @app.exception_handler(TimeoutError)
    async def connection_error(request: Request, exc: Exception) -> JSONResponse:
        if request.url.path.startswith("/api/v1/admin/"):
            error = Error(code="DATABASE_UNAVAILABLE", message="База данных недоступна")
            return JSONResponse(ErrorResponse(error=error).model_dump(), status_code=503)
        return await unexpected_error(request, exc)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled exception: %s", type(exc).__name__)
        error = Error(code="INTERNAL_ERROR", message="Внутренняя ошибка сервера")
        return JSONResponse(ErrorResponse(error=error).model_dump(), status_code=500)
