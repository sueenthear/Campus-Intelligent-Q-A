from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from backend.routers.review import verify_review_key
from backend.schemas import (
    HandoffActionRequest,
    HandoffCloseRequest,
    HandoffCreateRequest,
    HandoffSupplementRequest,
)
from backend.service import CampusService


def build_handoff_router(service: CampusService, expected_review_key: str) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["Handoff"])

    @router.post("/handoffs", status_code=201)
    def create_handoff(payload: HandoffCreateRequest) -> dict[str, Any]:
        return service.create_handoff(payload.model_dump())

    @router.get("/handoffs/{ticket_id}")
    def get_handoff(ticket_id: int, token: str = Query(default="", max_length=120)) -> dict[str, Any]:
        return service.get_handoff(ticket_id, access_token=token, require_token=True)

    @router.post("/handoffs/{ticket_id}/messages")
    def supplement_handoff(ticket_id: int, payload: HandoffSupplementRequest) -> dict[str, Any]:
        return service.supplement_handoff(ticket_id, payload.access_token, payload.sender, payload.content)

    @router.post("/handoffs/{ticket_id}/close")
    def close_handoff(ticket_id: int, payload: HandoffCloseRequest) -> dict[str, Any]:
        return service.close_handoff(ticket_id, payload.access_token, payload.note)

    @router.get("/review/handoffs")
    def review_list_handoffs(
        status: str = Query(default="", max_length=20),
        q: str = Query(default="", max_length=100),
    ) -> list[dict[str, Any]]:
        return service.list_handoffs(status, q.strip())

    @router.get("/review/handoffs/{ticket_id}")
    def review_get_handoff(ticket_id: int) -> dict[str, Any]:
        return service.get_handoff(ticket_id, require_token=False)

    @router.post("/review/handoffs/{ticket_id}/action")
    def review_handoff_action(ticket_id: int, payload: HandoffActionRequest) -> dict[str, Any]:
        verify_review_key(expected_review_key, payload.review_key)
        return service.handle_handoff_action(
            ticket_id,
            action=payload.action,
            operator=payload.operator,
            content=payload.content,
            basis=payload.basis,
        )

    return router
