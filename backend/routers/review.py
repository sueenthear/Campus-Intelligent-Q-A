from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, Query

from backend.config import DECISION_STATUS
from backend.exceptions import ForbiddenError, NotFoundError, ValidationError
from backend.schemas import (
    AnswerDecision,
    KnowledgeDecision,
    KnowledgeEntryCreateRequest,
    KnowledgeEntryDeleteRequest,
    KnowledgeEntryUpdateRequest,
)
from backend.service import CampusService


def verify_review_key(expected: str, received: str) -> None:
    if expected and not hmac.compare_digest(expected, received):
        raise ForbiddenError("审核口令不正确")


def build_review_router(service: CampusService, expected_review_key: str) -> APIRouter:
    router = APIRouter(prefix="/api/review", tags=["Review"])

    @router.get("/overview")
    def review_overview(
        audit_type: str = Query(default="", max_length=20),
        audit_limit: int = Query(default=30, ge=1, le=200),
    ) -> dict[str, Any]:
        return service.review_overview(audit_type=audit_type, audit_limit=audit_limit)

    @router.get("/knowledge")
    def review_knowledge_list(
        status: str = Query(default="", max_length=20),
        category: str = Query(default="", max_length=40),
        priority: str = Query(default="", max_length=20),
        q: str = Query(default="", max_length=100),
    ) -> list[dict[str, Any]]:
        return service.list_knowledge(status, category, priority, q.strip())

    @router.post("/knowledge", status_code=201)
    def create_knowledge(payload: KnowledgeEntryCreateRequest) -> dict[str, Any]:
        verify_review_key(expected_review_key, payload.review_key)
        return service.create_knowledge_entry(payload.model_dump())

    @router.get("/knowledge/{entry_id}")
    def review_knowledge_detail(entry_id: str) -> dict[str, Any]:
        detail = service.get_knowledge(entry_id)
        if detail is None:
            raise NotFoundError("知识条目不存在")
        return detail

    @router.put("/knowledge/{entry_id}")
    def update_knowledge(entry_id: str, payload: KnowledgeEntryUpdateRequest) -> dict[str, Any]:
        verify_review_key(expected_review_key, payload.review_key)
        return service.update_knowledge_entry(entry_id, payload.model_dump())

    @router.delete("/knowledge/{entry_id}")
    def delete_knowledge(entry_id: str, payload: KnowledgeEntryDeleteRequest) -> dict[str, Any]:
        verify_review_key(expected_review_key, payload.review_key)
        return service.delete_knowledge_entry(entry_id, payload.operator, payload.note)

    @router.post("/knowledge/{entry_id}/decision")
    def review_knowledge(entry_id: str, payload: KnowledgeDecision) -> dict[str, Any]:
        verify_review_key(expected_review_key, payload.review_key)
        if payload.decision in {"revise", "reject"} and not payload.note:
            raise ValidationError("退回修订或不采用时需要填写审核意见")
        result = service.review_knowledge(
            entry_id, DECISION_STATUS[payload.decision], payload.reviewer, payload.note
        )
        if result is None:
            raise NotFoundError("知识条目不存在")
        return result

    @router.get("/qa-history")
    def review_qa_history(
        status: str = Query(default="", max_length=20),
        category: str = Query(default="", max_length=40),
        q: str = Query(default="", max_length=100),
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict[str, Any]:
        return service.list_qa_history(status=status, category=category, query=q.strip(), limit=limit)

    @router.get("/answers")
    def review_answers(status: str = Query(default="", max_length=20)) -> list[dict[str, Any]]:
        return service.list_answers(status)

    @router.post("/answers/{answer_id}/decision")
    def review_answer(answer_id: int, payload: AnswerDecision) -> dict[str, Any]:
        verify_review_key(expected_review_key, payload.review_key)
        if payload.decision in {"revise", "reject", "withdraw"} and not payload.note:
            raise ValidationError("退回修订、不采用或撤回时需要填写审核意见")
        return service.review_answer(answer_id, payload.decision, payload.reviewer, payload.note)

    return router
