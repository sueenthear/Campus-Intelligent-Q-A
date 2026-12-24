from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from backend.config import SOURCE_TYPES


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=200)
    session_id: str = Field(default="", max_length=80)

    @field_validator("question")
    @classmethod
    def question_must_have_content(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("请输入更具体的问题")
        return value

    @field_validator("session_id")
    @classmethod
    def strip_session_id(cls, value: str) -> str:
        return value.strip()


class AnswerRequest(BaseModel):
    author: str = Field(min_length=1, max_length=30)
    content: str = Field(min_length=10, max_length=4000)
    source: str = Field(default="", max_length=1000)
    source_type: str = Field(min_length=1, max_length=20)
    owner: str = Field(default="", max_length=80)

    @field_validator("author", "content", "source", "owner")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("source_type")
    @classmethod
    def known_source_type(cls, value: str) -> str:
        if value not in SOURCE_TYPES:
            raise ValueError("请选择有效的来源类型")
        return value

    @model_validator(mode="after")
    def source_is_required_for_official_claims(self) -> "AnswerRequest":
        if self.source_type != "学生经验" and not self.source:
            raise ValueError("非学生经验类答案需要填写来源")
        return self


class VoteRequest(BaseModel):
    voter_key: str = Field(min_length=8, max_length=80)


class FeedbackRequest(BaseModel):
    voter_key: str = Field(min_length=8, max_length=80)
    helpful: bool
    reason: str = Field(default="", max_length=300)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        return value.strip()


class KnowledgeDecision(BaseModel):
    decision: Literal["publish", "pending", "revise", "reject", "expire"]
    reviewer: str = Field(min_length=1, max_length=30)
    note: str = Field(default="", max_length=1000)
    review_key: str = Field(default="", max_length=200)

    @field_validator("reviewer", "note")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class AnswerDecision(BaseModel):
    decision: Literal["approve", "revise", "reject", "withdraw"]
    reviewer: str = Field(min_length=1, max_length=30)
    note: str = Field(default="", max_length=1000)
    review_key: str = Field(default="", max_length=200)

    @field_validator("reviewer", "note")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class KnowledgeEntryCreateRequest(BaseModel):
    question: str = Field(min_length=2, max_length=300)
    answer: str = Field(min_length=5, max_length=6000)
    category: str = Field(min_length=1, max_length=40)
    terms: str = Field(default="", max_length=300)
    source: str = Field(default="", max_length=1000)
    source_type: str = Field(default="官网通知", min_length=1, max_length=20)
    owner: str = Field(default="", max_length=80)
    co_owner: str = Field(default="", max_length=80)
    scope: str = Field(default="全体在校学生", max_length=100)
    effective_date: str = Field(default="", max_length=20)
    expiry_date: str = Field(default="", max_length=20)
    status: Literal["草稿", "待审核", "已发布"] = "已发布"
    operator: str = Field(min_length=1, max_length=30)
    note: str = Field(default="", max_length=500)
    review_key: str = Field(default="", max_length=200)

    @field_validator(
        "question",
        "answer",
        "category",
        "terms",
        "source",
        "owner",
        "co_owner",
        "scope",
        "effective_date",
        "expiry_date",
        "operator",
        "note",
    )
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("source_type")
    @classmethod
    def known_source_type(cls, value: str) -> str:
        if value not in SOURCE_TYPES:
            raise ValueError("请选择有效的来源类型")
        return value

    @model_validator(mode="after")
    def require_source_when_published(self) -> "KnowledgeEntryCreateRequest":
        if self.status == "已发布" and not self.source:
            raise ValueError("直接发布的知识条目需要填写来源依据")
        return self


class KnowledgeEntryUpdateRequest(BaseModel):
    question: str = Field(min_length=2, max_length=300)
    answer: str = Field(min_length=5, max_length=6000)
    category: str = Field(min_length=1, max_length=40)
    terms: str = Field(default="", max_length=300)
    source: str = Field(default="", max_length=1000)
    source_type: str = Field(default="官网通知", min_length=1, max_length=20)
    owner: str = Field(default="", max_length=80)
    co_owner: str = Field(default="", max_length=80)
    scope: str = Field(default="全体在校学生", max_length=100)
    effective_date: str = Field(default="", max_length=20)
    expiry_date: str = Field(default="", max_length=20)
    status: Literal["草稿", "待审核", "已发布", "退回修订", "不采用", "已过期"] | None = None
    operator: str = Field(min_length=1, max_length=30)
    note: str = Field(default="", max_length=500)
    review_key: str = Field(default="", max_length=200)

    @field_validator(
        "question",
        "answer",
        "category",
        "terms",
        "source",
        "owner",
        "co_owner",
        "scope",
        "effective_date",
        "expiry_date",
        "operator",
        "note",
    )
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("source_type")
    @classmethod
    def known_source_type(cls, value: str) -> str:
        if value not in SOURCE_TYPES:
            raise ValueError("请选择有效的来源类型")
        return value


class KnowledgeEntryDeleteRequest(BaseModel):
    operator: str = Field(min_length=1, max_length=30)
    note: str = Field(default="", max_length=500)
    review_key: str = Field(default="", max_length=200)

    @field_validator("operator", "note")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class HandoffCreateRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    requester: str = Field(default="匿名同学", min_length=1, max_length=30)
    contact: str = Field(default="", max_length=100)
    context: str = Field(default="", max_length=1000)
    related_entry_id: str = Field(default="", max_length=40)

    @field_validator("question", "requester", "contact", "context", "related_entry_id")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("question")
    @classmethod
    def non_empty_question(cls, value: str) -> str:
        if len(value) < 2:
            raise ValueError("请描述需要人工协助的问题")
        return value


class HandoffSupplementRequest(BaseModel):
    access_token: str = Field(min_length=8, max_length=120)
    content: str = Field(min_length=2, max_length=2000)
    sender: str = Field(default="提问同学", min_length=1, max_length=30)

    @field_validator("content", "sender")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class HandoffCloseRequest(BaseModel):
    access_token: str = Field(min_length=8, max_length=120)
    note: str = Field(default="", max_length=500)

    @field_validator("note")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class HandoffActionRequest(BaseModel):
    action: Literal["claim", "request_info", "reply", "close"]
    operator: str = Field(min_length=1, max_length=30)
    content: str = Field(default="", max_length=4000)
    basis: str = Field(default="", max_length=1000)
    review_key: str = Field(default="", max_length=200)

    @field_validator("operator", "content", "basis")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_action_fields(self) -> "HandoffActionRequest":
        if self.action in {"request_info", "reply"} and not self.content:
            raise ValueError("回复或要求补充信息时必须填写内容")
        return self
