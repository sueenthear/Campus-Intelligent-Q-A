from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from backend.config import STATIC_DIR


def build_admin_pages_router() -> APIRouter:
    """Teacher/Admin management portal pages."""
    router = APIRouter(tags=["Admin Pages"])

    @router.get("/admin", include_in_schema=False)
    @router.get("/admin/{entry_id}", include_in_schema=False)
    @router.get("/review", include_in_schema=False)
    @router.get("/review/{entry_id}", include_in_schema=False)
    def admin_portal_page(entry_id: str | None = None) -> FileResponse:
        return FileResponse(STATIC_DIR / "admin.html")

    return router
