from typing import Any

from fastapi import FastAPI

from app.core.config import Settings
from app.modules.admin_auth.cookies import AUTH, BASE, name


def install_schema(app: FastAPI, config: Settings) -> None:
    generate = app.openapi

    def schema() -> dict[str, Any]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        spec = generate()
        schemes = spec["components"].setdefault("securitySchemes", {})
        for kind in ("access", "refresh"):
            schemes[f"admin_{kind}"] = {
                "type": "apiKey",
                "in": "cookie",
                "name": name(config, kind),
                "description": "HttpOnly. Браузер отправляет cookie автоматически.",
            }
        for path, methods in spec["paths"].items():
            if not path.startswith(BASE + "/"):
                continue
            for method, operation in methods.items():
                if path == AUTH + "/refresh":
                    operation["security"] = [{"admin_refresh": []}]
                elif path == AUTH + "/logout":
                    operation["security"] = [{"admin_access": []}, {"admin_refresh": []}, {}]
                elif path not in {AUTH + "/login", AUTH + "/csrf"}:
                    operation["security"] = [{"admin_access": []}]
                if method in {"post", "put", "patch", "delete"}:
                    operation.setdefault("parameters", []).append(
                        {
                            "in": "header",
                            "name": "X-CSRF-Token",
                            "required": True,
                            "schema": {"type": "string"},
                            "description": f"Cookie {name(config, 'csrf')}. Origin обязателен.",
                        }
                    )
        return spec

    app.openapi = schema
