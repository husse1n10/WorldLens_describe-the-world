"""Authenticate before body parsing; cap uploads; log only route templates."""

import asyncio
import secrets
import time
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from starlette.responses import JSONResponse

MAX_BODY = 7 * 1024 * 1024
PUBLIC_PATHS = {"/health", "/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}
PUBLIC_PATHS.update({"/", "/app", "/dashboard", "/static/app.js", "/static/styles.css"})


class RequestMiddleware:
    def __init__(self, app, token, audit):
        self.app, self.token, self.audit = app, token.encode("ascii"), audit
        self.upload_slots = asyncio.Semaphore(4)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started, request_id, status = time.monotonic(), str(uuid4()), 500
        headers = dict(scope["headers"])

        async def tracked_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"] = [
                    *[(k, v) for k, v in message.get("headers", []) if k.lower() not in (b"cache-control", b"x-server-time")],
                    (b"x-request-id", request_id.encode()),
                    (b"cache-control", b"no-store"),
                    (b"x-server-time", datetime.now(timezone.utc).isoformat().encode()),
                ]
            await send(message)

        async def reject(code, detail):
            extra = {"WWW-Authenticate": "Bearer"} if code == 401 else {}
            await JSONResponse({"detail": detail}, status_code=code, headers=extra)(
                scope, receive, tracked_send
            )

        try:
            if scope["path"] not in PUBLIC_PATHS:
                parts = headers.get(b"authorization", b"").split(b" ", 1)
                if (
                    len(parts) != 2
                    or parts[0].lower() != b"bearer"
                    or not secrets.compare_digest(parts[1], self.token)
                ):
                    return await reject(401, "Invalid app access token.")
            try:
                length = int(headers.get(b"content-length", b"0"))
            except ValueError:
                return await reject(400, "Invalid Content-Length.")
            if length > MAX_BODY:
                return await reject(413, "Request exceeds the upload limit.")
            received = 0

            async def bounded_receive():
                nonlocal received
                message = await receive()
                received += len(message.get("body", b""))
                if received > MAX_BODY:
                    raise HTTPException(413, "Request exceeds the upload limit.")
                return message

            if scope["method"] in ("POST", "PATCH"):
                if self.upload_slots.locked():
                    return await reject(429, "Too many simultaneous requests. Try again later.")
                async with self.upload_slots:
                    await self.app(scope, bounded_receive, tracked_send)
            else:
                await self.app(scope, bounded_receive, tracked_send)
        finally:
            route = getattr(scope.get("route"), "path", "unmatched")
            self.audit.event(
                "http_request",
                request_id=request_id,
                method=scope["method"],
                route=route,
                status=status,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
