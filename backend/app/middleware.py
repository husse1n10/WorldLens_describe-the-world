"""Authenticate before body parsing; cap uploads; log only route templates."""

import asyncio
import re
import secrets
import time
from datetime import datetime, timezone
from ipaddress import ip_address
from uuid import uuid4

from fastapi import HTTPException
from starlette.responses import JSONResponse

from .accounts import LEGACY_ACTOR

MAX_BODY = 7 * 1024 * 1024
PUBLIC_PATHS = {"/health", "/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}
PUBLIC_PATHS.update({
    "/", "/app", "/dashboard", "/admin-dashboard", "/static/app.js", "/static/styles.css",
    "/static/dashboard.css", "/static/dashboard.js",
    "/static/mobile.css", "/static/mobile.js", "/static/worldlens.svg",
    "/static/worldlens.webmanifest",
})


ADMIN_DASHBOARD_ASSET = re.compile(r"/static/admin-dashboard/assets/[A-Za-z0-9_.-]+\.(?:js|css)")

class RequestMiddleware:
    def __init__(self, app, token, audit, accounts=None):
        self.app, self.token, self.audit = app, token.encode("ascii"), audit
        self.accounts = accounts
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
            path = scope["path"]
            credential_request = path.rstrip("/") in ("/auth/login", "/auth/register")
            public = (
                path in PUBLIC_PATHS or path.rstrip("/") == "/auth/mode"
                or (scope["method"] in ("GET", "HEAD") and ADMIN_DASHBOARD_ASSET.fullmatch(path))
            )
            if self.accounts and (credential_request or not public) and scope["scheme"] != "https":
                try:
                    local = ip_address((scope.get("client") or ("",))[0]).is_loopback
                except ValueError:
                    local = False
                if not local:
                    return await reject(403, "Use HTTPS for WorldLens accounts.")
            if not (public or credential_request):
                scheme, _, token = headers.get(b"authorization", b"").partition(b" ")
                actor = None
                if scheme.lower() == b"bearer" and token:
                    if self.accounts:
                        actor = await asyncio.to_thread(self.accounts.authenticate, token)
                    elif secrets.compare_digest(token, self.token):
                        actor = LEGACY_ACTOR
                if actor is None:
                    return await reject(401, "Sign in to WorldLens." if self.accounts else "Invalid app access token.")
                scope.setdefault("state", {})["actor"] = actor
            limit = 2048 if credential_request else MAX_BODY
            try:
                length = int(headers.get(b"content-length", b"0"))
            except ValueError:
                return await reject(400, "Invalid Content-Length.")
            if length > limit:
                return await reject(413, "Request exceeds the upload limit.")
            received = 0

            async def bounded_receive():
                nonlocal received
                message = await receive()
                received += len(message.get("body", b""))
                if received > limit:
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
