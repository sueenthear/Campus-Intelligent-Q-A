from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from backend.exceptions import NotFoundError
from backend.schemas import AnswerRequest, VoteRequest
from backend.service import CampusService


def build_community_router(service: CampusService) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["Community"])

    @router.get("/questions")
    def questions(
        status: str = Query(default="", max_length=20),
        q: str = Query(default="", max_length=100),
    ) -> list[dict[str, Any]]:
        return service.list_questions(status, q.strip())

    @router.get("/questions/{question_id}")
    def question_detail(question_id: int) -> dict[str, Any]:
        question = service.get_question(question_id)
        if question is None:
            raise NotFoundError("问题不存在")
        return question

    @router.post("/questions/{question_id}/answers", status_code=201)
    def add_answer(question_id: int, payload: AnswerRequest) -> dict[str, Any]:
        return service.add_answer(question_id, payload.model_dump())

    @router.post("/answers/{answer_id}/helpful")
    def vote_helpful(answer_id: int, payload: VoteRequest) -> dict[str, Any]:
        return service.vote_helpful(answer_id, payload.voter_key)

    return router
