from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from backend.config import STATIC_DIR


def build_student_pages_router() -> APIRouter:
    """Student-facing pages: Q&A desk and community pending pool."""
    router = APIRouter(tags=["Student Pages"])

    @router.get("/", include_in_schema=False)
    def student_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @router.get("/pending", include_in_schema=False)
    def student_pending_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "pending.html")

    return router
