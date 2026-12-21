from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import Error, ErrorResponse


class BodyLimit:
    def __init__(self, app: ASGIApp, limit: int) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # The authenticated photo endpoint enforces its own streaming limit.
        if scope["method"] == "POST" and scope["path"] == "/api/v1/admin/product-photos":
            await self.app(scope, receive, send)
            return

        async def reject() -> None:
            error = Error(code="REQUEST_TOO_LARGE", message="Превышен размер запроса")
            response = JSONResponse(ErrorResponse(error=error).model_dump(), status_code=413)
            await response(scope, receive, send)

        for name, value in scope["headers"]:
            if name.lower() == b"content-length":
                length = value.strip().lstrip(b"0")
                if len(length) > 10 or (length.isdigit() and int(length) > self.limit):
                    await reject()
                    return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > self.limit:
                await reject()
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        consumed = False

        async def replay() -> Message:
            nonlocal consumed
            if consumed:
                return await receive()
            consumed = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)
