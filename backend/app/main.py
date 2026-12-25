"""Application factory."""

from __future__ import annotations

import re
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import admin, auth, cases, detection, events, health, reports, simulator
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging, get_logger, request_id_ctx
from app.core.redis import close_redis
from app.db.session import dispose_engine
from app.simulator import runner

log = get_logger("fraudshield.http")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9\-]{8,64}$")
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await runner.shutdown()
    await close_redis()
    await dispose_engine()


class RequestContextMiddleware:
    """Request id, access log and security headers. Plain ASGI so streaming responses pass through."""

    def __init__(self, app, docs_paths: set[str], hsts: bool) -> None:
        self.app, self.docs_paths, self.hsts = app, docs_paths, hsts

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        given = request.headers.get("x-request-id", "")
        rid = given if _REQUEST_ID.match(given) else uuid.uuid4().hex
        token = request_id_ctx.set(rid)
        started, status = time.perf_counter(), 500

        async def send_wrapper(message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                extra = dict(_SECURITY_HEADERS)
                if scope["path"] in self.docs_paths:
                    extra.pop("Content-Security-Policy")  # Swagger UI loads its own assets
                if self.hsts:
                    extra["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
                present = {k.lower() for k, _ in message["headers"]}
                extra["X-Request-ID"] = rid
                if b"cache-control" not in present:
                    extra["Cache-Control"] = "no-store"
                message["headers"] = [*message["headers"],
                                      *((k.encode(), v.encode()) for k, v in extra.items())]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            log.info("request", extra={"fields": {
                "method": scope["method"], "path": scope["path"], "status": status,
                "ms": round((time.perf_counter() - started) * 1000, 1)}})
            request_id_ctx.reset(token)


def create_app() -> FastAPI:
    s = get_settings()
    configure_logging(s.log_level)
    prefix = s.api_prefix
    docs = None if s.is_production else f"{prefix}/docs"
    app = FastAPI(title="FraudShield API", version="1.0.0", lifespan=lifespan, docs_url=docs, redoc_url=None,
                  openapi_url=None if s.is_production else f"{prefix}/openapi.json",
                  description="Fraud monitoring and security operations. Risk scores are triage indicators, "
                              "not calibrated fraud probabilities.")
    register_error_handlers(app)
    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                           allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                           allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Request-ID"])
    app.add_middleware(RequestContextMiddleware, docs_paths={docs} if docs else set(), hsts=s.is_production)

    api = APIRouter(prefix=prefix)
    for r in (auth.router, admin.users, admin.organizations, events.transactions, events.auth_events,
              detection.fraud, detection.rules, cases.alerts, cases.incidents, cases.evidence, reports.router,
              admin.audit_logs, simulator.router, health.router, admin.workspace):
        api.include_router(r)
    app.include_router(api)
    return app


app = create_app()
