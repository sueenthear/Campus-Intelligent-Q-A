from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.config import STATIC_DIR, Settings
from backend.exceptions import AppError
from backend.routers.admin_pages import build_admin_pages_router
from backend.routers.community import build_community_router
from backend.routers.handoff import build_handoff_router
from backend.routers.qa import build_qa_router
from backend.routers.review import build_review_router
from backend.routers.student_pages import build_student_pages_router
from backend.service import CampusService


logger = logging.getLogger("campus_qa")


def create_app(
    service: CampusService | None = None,
    review_key: str | None = None,
) -> FastAPI:
    settings = Settings.from_env(review_key=review_key)
    resolved_service = service or CampusService(db_path=settings.db_path, review_key=settings.review_key)
    if service is not None and review_key is not None:
        resolved_service._review_key_override = review_key

    application = FastAPI(
        title=settings.app_title,
        version=settings.app_version,
        docs_url="/api/docs" if settings.enable_docs else None,
        redoc_url="/api/redoc" if settings.enable_docs else None,
        openapi_url="/api/openapi.json" if settings.enable_docs else None,
    )

    @application.middleware("http")
    async def request_context_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time"] = f"{elapsed_ms:.1f}ms"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.url.path.startswith("/api/"):
            logger.info("%s %s -> %s (%.1fms) [%s]", request.method, request.url.path, response.status_code, elapsed_ms, request_id)
        return response

    @application.exception_handler(AppError)
    async def handle_app_error(_request: Request, error: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail, "error_code": error.error_code},
        )

    application.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    application.include_router(build_student_pages_router())
    application.include_router(build_admin_pages_router())
    application.include_router(build_qa_router(resolved_service))
    application.include_router(build_community_router(resolved_service))
    application.include_router(build_review_router(resolved_service, settings.review_key))
    application.include_router(build_handoff_router(resolved_service, settings.review_key))

    return application
