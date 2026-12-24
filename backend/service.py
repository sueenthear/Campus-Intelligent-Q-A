from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from backend.community_store import CommunityStore
from backend.config import DEFAULT_DB_PATH, DICTIONARY_PATH, KB_PATH
from backend.exceptions import ConflictError, NotFoundError
from backend.privacy import privacy_summary
from backend.qa_engine import CampusSearch, FeatureExtractor


class CampusService:
    def __init__(self, db_path: Path | str | None = None, review_key: str | None = None):
        self.searcher = CampusSearch(KB_PATH, DICTIONARY_PATH)
        self.extractor = FeatureExtractor(self.searcher.dictionary_items)
        self.store = CommunityStore(Path(db_path or os.getenv("CAMPUS_DB_PATH", DEFAULT_DB_PATH)))
        self._review_key_override = review_key

    @property
    def review_key_required(self) -> bool:
        key = self._review_key_override if self._review_key_override is not None else os.getenv("CAMPUS_REVIEW_KEY", "")
        return bool(key)

    def _kb_overlay_kwargs(self) -> dict[str, Any]:
        return {
            "overrides": self.store.get_overrides(),
            "extensions": self.store.get_extensions(),
            "custom_entries": self.store.get_custom_entries(),
            "field_edits": self.store.get_entry_edits(),
            "deleted_ids": self.store.get_deleted_entry_ids(),
        }

    def search(self, question: str) -> dict[str, Any]:
        result = self.searcher.search(question, **self._kb_overlay_kwargs())
        if result["status"] == "matched" and result["answer"]:
            result["answer"]["feedback"] = self.store.get_feedback_stats(result["answer"]["id"])
        return result

    def browse(self, category: str = "", query: str = "", limit: int = 30) -> list[dict[str, Any]]:
        return self.searcher.browse(
            category=category,
            query=query,
            limit=limit,
            **self._kb_overlay_kwargs(),
        )

    def ask(self, question: str, session_id: str = "") -> dict[str, Any]:
        privacy = privacy_summary(question)
        result = self.search(question)
        result["privacy"] = {
            "has_sensitive": privacy["has_sensitive"],
            "warnings": privacy["warnings"],
            "message": privacy.get("message", ""),
        }
        safe_question = privacy["masked_text"] if privacy["has_sensitive"] else question
        if result["status"] == "matched":
            result["pool"] = None
            answer = result["answer"]
            self.store.record_qa_history(
                session_id=session_id,
                question=safe_question,
                status="matched",
                matched_entry_id=answer.get("id") or "",
                matched_question=answer.get("question") or "",
                matched_version=answer.get("version") or "",
                answer_excerpt=answer.get("text") or "",
                category=answer.get("category") or "",
                score=float(answer.get("score") or 0.0),
                has_sensitive=privacy["has_sensitive"],
            )
            return result
        # Redact sensitive personal identifiers before persisting into public community pool (FR-10)
        features = self.extractor.extract(safe_question)
        pool = self.store.create_or_join_question(safe_question, features)
        result["pool"] = pool
        result["features"] = features
        top_candidate = (result.get("candidates") or [None])[0]
        self.store.record_qa_history(
            session_id=session_id,
            question=safe_question,
            status=result["status"],
            matched_entry_id=(top_candidate or {}).get("id") or "",
            matched_question=(top_candidate or {}).get("question") or "",
            category=(features.get("category") or {}).get("label") or "",
            score=float((top_candidate or {}).get("score") or 0.0),
            has_sensitive=privacy["has_sensitive"],
            pool_question_id=pool["id"],
        )
        return result

    def list_qa_history(
        self,
        status: str = "",
        category: str = "",
        query: str = "",
        limit: int = 100,
    ) -> dict[str, Any]:
        return self.store.list_qa_history(status=status, category=category, query=query, limit=limit)

    def submit_feedback(self, entry_id: str, voter_key: str, helpful: bool, reason: str = "") -> dict[str, Any]:
        if self.get_knowledge(entry_id) is None:
            raise NotFoundError("知识条目不存在")
        return self.store.submit_feedback(entry_id, voter_key, helpful, reason)

    def health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "knowledge": self.searcher.summary(**self._kb_overlay_kwargs()),
            "community": self.store.stats(),
            "review_key_required": self.review_key_required,
            "examples": [
                "一卡通丢了怎么挂失？",
                "选课系统在校外怎么进？",
                "缓考怎么申请？",
                "宿舍设施坏了怎么报修？",
            ],
        }

    # ── Community Questions & Answers ──────────────────────────────

    def list_questions(self, status: str, query: str) -> list[dict[str, Any]]:
        return self.store.list_questions(status, query)

    def get_question(self, question_id: int) -> dict[str, Any] | None:
        return self.store.get_question(question_id)

    def add_answer(self, question_id: int, payload: dict[str, str]) -> dict[str, Any]:
        return self.store.add_answer(
            question_id=question_id,
            author=payload["author"].strip(),
            content=payload["content"].strip(),
            source=payload.get("source", "").strip(),
            source_type=payload["source_type"],
            owner=payload.get("owner", "").strip(),
        )

    def vote_helpful(self, answer_id: int, voter_key: str) -> dict[str, Any]:
        return self.store.vote_helpful(answer_id, voter_key)

    # ── Review & Governance ────────────────────────────────────────

    def review_overview(self, audit_type: str = "", audit_limit: int = 30) -> dict[str, Any]:
        entries = self.searcher.compose(**self._kb_overlay_kwargs())
        statuses: dict[str, int] = {}
        categories: dict[str, int] = {}
        priorities = {"high": 0, "medium": 0, "low": 0}
        for entry in entries:
            status = entry.get("状态", "未知")
            statuses[status] = statuses.get(status, 0) + 1
            category = entry.get("所属分类") or "未分类"
            categories[category] = categories.get(category, 0) + 1
            features = self.extractor.extract(entry.get("标准问法", ""), entry)
            priorities[features["quality"]["priority"]] += 1
        community = self.store.stats()
        return {
            "review_key_required": self.review_key_required,
            "knowledge": {
                "total": len(entries),
                "statuses": statuses,
                "categories": categories,
                "priorities": priorities,
            },
            "community": community,
            "audit": self.store.recent_audit(limit=audit_limit, target_type=audit_type),
        }

    def list_knowledge(
        self,
        status: str = "",
        category: str = "",
        priority: str = "",
        query: str = "",
    ) -> list[dict[str, Any]]:
        feedback_map = self.store.get_all_feedback_stats()
        items = []
        for entry in self.searcher.compose(**self._kb_overlay_kwargs()):
            features = self.extractor.extract(entry.get("标准问法", ""), entry)
            if status and entry.get("状态") != status:
                continue
            if category and entry.get("所属分类") != category:
                continue
            if priority and features["quality"]["priority"] != priority:
                continue
            searchable = " ".join(
                str(entry.get(field) or "")
                for field in ("问题ID", "标准问法", "关联词条", "答案正文", "来源", "主责部门")
            )
            if query and query.casefold() not in searchable.casefold():
                continue
            entry_id = entry.get("问题ID")
            items.append(
                {
                    "id": entry_id,
                    "question": entry.get("标准问法"),
                    "category": entry.get("所属分类"),
                    "status": entry.get("状态"),
                    "source_type": entry.get("来源类型"),
                    "owner": entry.get("主责部门"),
                    "updated_at": entry.get("更新时间"),
                    "priority": features["quality"]["priority"],
                    "risk_count": len(features["risks"]),
                    "feedback": feedback_map.get(entry_id, {"helpful": 0, "unhelpful": 0}),
                    "features": features,
                }
            )
        priority_order = {"high": 0, "medium": 1, "low": 2}
        items.sort(key=lambda item: (priority_order[item["priority"]], item["id"]))
        return items

    def get_knowledge(self, entry_id: str) -> dict[str, Any] | None:
        detail = self.searcher.entry_detail(entry_id, **self._kb_overlay_kwargs())
        if detail is not None:
            detail["feedback"] = self.store.get_feedback_stats(entry_id)
        return detail

    def create_knowledge_entry(self, payload: dict[str, Any]) -> dict[str, Any]:
        created = self.store.create_knowledge_entry(payload)
        detail = self.get_knowledge(created["entry_id"])
        assert detail is not None
        return detail

    def update_knowledge_entry(self, entry_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        detail = self.get_knowledge(entry_id)
        if detail is None:
            raise NotFoundError("知识条目不存在")
        if detail["entry"].get("社区来源"):
            raise ConflictError("社区来源条目请在“社区回答”页管理或撤回")
        self.store.update_knowledge_entry(entry_id, payload)
        updated = self.get_knowledge(entry_id)
        assert updated is not None
        return updated

    def delete_knowledge_entry(self, entry_id: str, operator: str, note: str = "") -> dict[str, Any]:
        detail = self.get_knowledge(entry_id)
        if detail is None:
            raise NotFoundError("知识条目不存在")
        if detail["entry"].get("社区来源"):
            raise ConflictError("社区来源条目请在“社区回答”页撤回")
        return self.store.delete_knowledge_entry(entry_id, operator, note)

    def review_knowledge(self, entry_id: str, status: str, reviewer: str, note: str) -> dict[str, Any] | None:
        detail = self.get_knowledge(entry_id)
        if detail is None:
            return None
        if detail["entry"].get("社区来源"):
            raise ConflictError("社区知识请在社区回答页审核或撤回")
        return self.store.review_knowledge(entry_id, status, reviewer, note)

    def list_answers(self, status: str = "") -> list[dict[str, Any]]:
        return self.store.list_answers(status)

    def review_answer(self, answer_id: int, decision: str, reviewer: str, note: str) -> dict[str, Any]:
        return self.store.review_answer(answer_id, decision, reviewer, note)

    # ── Human Handoff Tickets ──────────────────────────────────────

    def create_handoff(self, payload: dict[str, str]) -> dict[str, Any]:
        return self.store.create_handoff(
            question=payload["question"],
            requester=payload.get("requester") or "匿名同学",
            contact=payload.get("contact", ""),
            context=payload.get("context", ""),
            related_entry_id=payload.get("related_entry_id", ""),
        )

    def get_handoff(self, ticket_id: int, access_token: str | None = None, *, require_token: bool = True) -> dict[str, Any]:
        return self.store.get_handoff(ticket_id, access_token=access_token, require_token=require_token)

    def supplement_handoff(self, ticket_id: int, access_token: str, sender: str, content: str) -> dict[str, Any]:
        return self.store.add_handoff_supplement(ticket_id, access_token, sender, content)

    def close_handoff(self, ticket_id: int, access_token: str, note: str = "") -> dict[str, Any]:
        return self.store.close_handoff_by_user(ticket_id, access_token, note)

    def list_handoffs(self, status: str = "", query: str = "") -> list[dict[str, Any]]:
        return self.store.list_handoffs(status, query)

    def handle_handoff_action(
        self,
        ticket_id: int,
        action: str,
        operator: str,
        content: str = "",
        basis: str = "",
    ) -> dict[str, Any]:
        return self.store.handle_handoff_action(ticket_id, action, operator, content, basis)
