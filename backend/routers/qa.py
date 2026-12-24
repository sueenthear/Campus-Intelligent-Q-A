from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from backend.schemas import AskRequest, FeedbackRequest
from backend.service import CampusService


def build_qa_router(service: CampusService) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["Q&A"])

    @router.get("/health")
    def health() -> dict[str, Any]:
        return service.health()

    @router.get("/search")
    def search(q: str = Query(default="", max_length=200)) -> dict[str, Any]:
        return service.search(q)

    @router.get("/browse")
    def browse(
        category: str = Query(default="", max_length=40),
        q: str = Query(default="", max_length=100),
        limit: int = Query(default=24, ge=1, le=100),
    ) -> list[dict[str, Any]]:
        return service.browse(category=category, query=q, limit=limit)

    @router.post("/ask")
    def ask(payload: AskRequest) -> dict[str, Any]:
        return service.ask(payload.question, session_id=payload.session_id)

    @router.post("/knowledge/{entry_id}/feedback")
    def submit_feedback(entry_id: str, payload: FeedbackRequest) -> dict[str, Any]:
        return service.submit_feedback(entry_id, payload.voter_key, payload.helpful, payload.reason)

    return router
