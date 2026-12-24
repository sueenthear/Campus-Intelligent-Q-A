from __future__ import annotations

import hmac
import json
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from rapidfuzz import fuzz

from backend.config import ANSWER_DECISION_STATUS, OPEN_QUESTION_STATUSES, SOURCE_TYPES
from backend.exceptions import ConflictError, ForbiddenError, NotFoundError
from backend.qa_engine import normalize


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class CommunityStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS questions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    normalized TEXT NOT NULL UNIQUE,
                    question TEXT NOT NULL,
                    features_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT '待回答',
                    ask_count INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS answers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
                    author TEXT NOT NULL,
                    content TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT '',
                    source_type TEXT NOT NULL,
                    owner TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT '待审核',
                    helpful_count INTEGER NOT NULL DEFAULT 0,
                    reviewer TEXT,
                    review_note TEXT,
                    reviewed_at TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS answer_votes (
                    answer_id INTEGER NOT NULL REFERENCES answers(id) ON DELETE CASCADE,
                    voter_key TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (answer_id, voter_key)
                );
                CREATE TABLE IF NOT EXISTS kb_reviews (
                    entry_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    reviewer TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    reviewed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS kb_custom_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    entry_id TEXT NOT NULL UNIQUE,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    category TEXT NOT NULL,
                    terms TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '',
                    source_type TEXT NOT NULL DEFAULT '官网通知',
                    owner TEXT NOT NULL DEFAULT '',
                    co_owner TEXT NOT NULL DEFAULT '',
                    scope TEXT NOT NULL DEFAULT '全体在校学生',
                    effective_date TEXT NOT NULL DEFAULT '',
                    expiry_date TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT '已发布',
                    version INTEGER NOT NULL DEFAULT 1,
                    operator TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS kb_entry_edits (
                    entry_id TEXT PRIMARY KEY,
                    fields_json TEXT NOT NULL,
                    version_bump INTEGER NOT NULL DEFAULT 1,
                    operator TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS kb_deleted_entries (
                    entry_id TEXT PRIMARY KEY,
                    operator TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    deleted_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS knowledge_extensions (
                    entry_id TEXT PRIMARY KEY,
                    question_id INTEGER NOT NULL UNIQUE REFERENCES questions(id),
                    answer_id INTEGER NOT NULL REFERENCES answers(id),
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    category TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    terms TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '',
                    source_type TEXT NOT NULL,
                    owner TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT '已发布',
                    version INTEGER NOT NULL DEFAULT 1,
                    reviewer TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS knowledge_feedback (
                    entry_id TEXT NOT NULL,
                    voter_key TEXT NOT NULL,
                    helpful INTEGER NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (entry_id, voter_key)
                );
                CREATE TABLE IF NOT EXISTS handoff_tickets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    access_token TEXT NOT NULL,
                    requester TEXT NOT NULL DEFAULT '匿名同学',
                    contact TEXT NOT NULL DEFAULT '',
                    question TEXT NOT NULL,
                    context TEXT NOT NULL DEFAULT '',
                    related_entry_id TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT '待人工',
                    assignee TEXT,
                    basis TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS handoff_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket_id INTEGER NOT NULL REFERENCES handoff_tickets(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    sender TEXT NOT NULL,
                    content TEXT NOT NULL,
                    basis TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS qa_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL DEFAULT '',
                    question TEXT NOT NULL,
                    status TEXT NOT NULL,
                    matched_entry_id TEXT NOT NULL DEFAULT '',
                    matched_question TEXT NOT NULL DEFAULT '',
                    matched_version TEXT NOT NULL DEFAULT '',
                    answer_excerpt TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT '',
                    score REAL NOT NULL DEFAULT 0,
                    has_sensitive INTEGER NOT NULL DEFAULT 0,
                    pool_question_id INTEGER,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    target_type TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_questions_status ON questions(status);
                CREATE INDEX IF NOT EXISTS idx_answers_question ON answers(question_id);
                CREATE INDEX IF NOT EXISTS idx_answers_status ON answers(status);
                CREATE INDEX IF NOT EXISTS idx_feedback_entry ON knowledge_feedback(entry_id);
                CREATE INDEX IF NOT EXISTS idx_handoff_status ON handoff_tickets(status);
                CREATE INDEX IF NOT EXISTS idx_handoff_messages_ticket ON handoff_messages(ticket_id);
                CREATE INDEX IF NOT EXISTS idx_qa_history_status ON qa_history(status);
                CREATE INDEX IF NOT EXISTS idx_qa_history_created ON qa_history(created_at);
                """
            )

    @staticmethod
    def _question_summary(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["features"] = json.loads(item.pop("features_json"))
        item["id_label"] = f"Q-{item['id']:04d}"
        return item

    @staticmethod
    def _answer(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["id_label"] = f"A-{item['id']:04d}"
        return item

    @staticmethod
    def _ticket_summary(row: sqlite3.Row, include_token: bool = False) -> dict[str, Any]:
        item = dict(row)
        if not include_token:
            item.pop("access_token", None)
        item["id_label"] = f"T-{item['id']:04d}"
        return item

    # ── Community Questions & Answers ──────────────────────────────

    def create_or_join_question(self, question: str, features: dict[str, Any]) -> dict[str, Any]:
        normalized = normalize(question)
        timestamp = now_iso()
        with self._connect() as connection:
            existing = connection.execute(
                "SELECT * FROM questions WHERE normalized = ?", (normalized,)
            ).fetchone()
            if existing is None:
                candidates = connection.execute(
                    "SELECT * FROM questions WHERE status IN ('待回答', '待审核')"
                ).fetchall()
                similar = max(
                    candidates,
                    key=lambda row: fuzz.ratio(normalized, row["normalized"]),
                    default=None,
                )
                if similar and fuzz.ratio(normalized, similar["normalized"]) >= 90:
                    existing = similar
            if existing:
                connection.execute(
                    "UPDATE questions SET ask_count = ask_count + 1, updated_at = ? WHERE id = ?",
                    (timestamp, existing["id"]),
                )
                question_id = existing["id"]
                joined = True
            else:
                cursor = connection.execute(
                    """
                    INSERT INTO questions (normalized, question, features_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (normalized, question, json.dumps(features, ensure_ascii=False), timestamp, timestamp),
                )
                question_id = cursor.lastrowid
                joined = False
            row = connection.execute(
                """
                SELECT q.*,
                       COUNT(a.id) AS answer_count,
                       COALESCE(SUM(CASE WHEN a.status = '待审核' THEN 1 ELSE 0 END), 0) AS pending_count,
                       COALESCE(SUM(CASE WHEN a.status = '已通过' THEN 1 ELSE 0 END), 0) AS approved_count
                FROM questions q
                LEFT JOIN answers a ON a.question_id = q.id
                WHERE q.id = ?
                GROUP BY q.id
                """,
                (question_id,),
            ).fetchone()
        result = self._question_summary(row)
        result["joined_existing"] = joined
        return result

    def list_questions(self, status: str = "", query: str = "") -> list[dict[str, Any]]:
        clauses = []
        parameters: list[Any] = []
        if status:
            clauses.append("q.status = ?")
            parameters.append(status)
        if query:
            clauses.append("q.question LIKE ?")
            parameters.append(f"%{query}%")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT q.*,
                       COUNT(a.id) AS answer_count,
                       COALESCE(SUM(CASE WHEN a.status = '待审核' THEN 1 ELSE 0 END), 0) AS pending_count,
                       COALESCE(SUM(CASE WHEN a.status = '已通过' THEN 1 ELSE 0 END), 0) AS approved_count
                FROM questions q
                LEFT JOIN answers a ON a.question_id = q.id
                {where}
                GROUP BY q.id
                ORDER BY
                    CASE q.status WHEN '待回答' THEN 0 WHEN '待审核' THEN 1 ELSE 2 END,
                    q.ask_count DESC,
                    q.updated_at DESC
                """,
                parameters,
            ).fetchall()
        return [self._question_summary(row) for row in rows]

    def get_question(self, question_id: int) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT q.*,
                       COUNT(a.id) AS answer_count,
                       COALESCE(SUM(CASE WHEN a.status = '待审核' THEN 1 ELSE 0 END), 0) AS pending_count,
                       COALESCE(SUM(CASE WHEN a.status = '已通过' THEN 1 ELSE 0 END), 0) AS approved_count
                FROM questions q
                LEFT JOIN answers a ON a.question_id = q.id
                WHERE q.id = ?
                GROUP BY q.id
                """,
                (question_id,),
            ).fetchone()
            if row is None:
                return None
            answers = connection.execute(
                "SELECT * FROM answers WHERE question_id = ? ORDER BY helpful_count DESC, id DESC",
                (question_id,),
            ).fetchall()
        result = self._question_summary(row)
        result["answers"] = [self._answer(answer) for answer in answers]
        return result

    def add_answer(
        self,
        question_id: int,
        author: str,
        content: str,
        source: str,
        source_type: str,
        owner: str,
    ) -> dict[str, Any]:
        timestamp = now_iso()
        with self._connect() as connection:
            question = connection.execute(
                "SELECT id FROM questions WHERE id = ?", (question_id,)
            ).fetchone()
            if question is None:
                raise NotFoundError("问题不存在")
            cursor = connection.execute(
                """
                INSERT INTO answers
                    (question_id, author, content, source, source_type, owner, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (question_id, author, content, source, source_type, owner, timestamp),
            )
            answer_id = cursor.lastrowid
            self._recalculate_question(connection, question_id, timestamp)
            row = connection.execute("SELECT * FROM answers WHERE id = ?", (answer_id,)).fetchone()
        return self._answer(row)

    def vote_helpful(self, answer_id: int, voter_key: str) -> dict[str, Any]:
        with self._connect() as connection:
            answer = connection.execute("SELECT id FROM answers WHERE id = ?", (answer_id,)).fetchone()
            if answer is None:
                raise NotFoundError("答案不存在")
            cursor = connection.execute(
                "INSERT OR IGNORE INTO answer_votes (answer_id, voter_key, created_at) VALUES (?, ?, ?)",
                (answer_id, voter_key, now_iso()),
            )
            if cursor.rowcount:
                connection.execute(
                    "UPDATE answers SET helpful_count = helpful_count + 1 WHERE id = ?", (answer_id,)
                )
            row = connection.execute(
                "SELECT helpful_count FROM answers WHERE id = ?", (answer_id,)
            ).fetchone()
        return {"helpful_count": row["helpful_count"], "voted": True}

    @staticmethod
    def _recalculate_question(connection: sqlite3.Connection, question_id: int, timestamp: str) -> None:
        pending = connection.execute(
            "SELECT COUNT(*) FROM answers WHERE question_id = ? AND status = '待审核'",
            (question_id,),
        ).fetchone()[0]
        extension = connection.execute(
            """
            SELECT 1 FROM knowledge_extensions
            WHERE question_id = ? AND status = '已发布'
            """,
            (question_id,),
        ).fetchone()
        if pending:
            status = "待审核"
        elif extension:
            status = "已解决"
        else:
            status = "待回答"
        connection.execute(
            "UPDATE questions SET status = ?, updated_at = ? WHERE id = ?",
            (status, timestamp, question_id),
        )

    # ── Knowledge Reviews & Extensions ─────────────────────────────

    def get_overrides(self) -> dict[str, dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute("SELECT * FROM kb_reviews").fetchall()
        return {row["entry_id"]: dict(row) for row in rows}

    def get_extensions(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM knowledge_extensions ORDER BY updated_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def get_custom_entries(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM kb_custom_entries ORDER BY id DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def get_entry_edits(self) -> dict[str, dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute("SELECT * FROM kb_entry_edits").fetchall()
        result: dict[str, dict[str, Any]] = {}
        for row in rows:
            item = dict(row)
            item["fields"] = json.loads(item.pop("fields_json"))
            result[row["entry_id"]] = item
        return result

    def get_deleted_entry_ids(self) -> set[str]:
        with self._connect() as connection:
            rows = connection.execute("SELECT entry_id FROM kb_deleted_entries").fetchall()
        return {row["entry_id"] for row in rows}

    def create_knowledge_entry(self, payload: dict[str, Any]) -> dict[str, Any]:
        timestamp = now_iso()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT COALESCE(MAX(id), 0) AS max_id FROM kb_custom_entries"
            ).fetchone()
            next_num = int(row["max_id"]) + 1
            entry_id = f"ADM-{next_num:04d}"
            connection.execute(
                """
                INSERT INTO kb_custom_entries
                    (entry_id, question, answer, category, terms, source, source_type,
                     owner, co_owner, scope, effective_date, expiry_date, status,
                     version, operator, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (
                    entry_id,
                    payload["question"],
                    payload["answer"],
                    payload["category"],
                    payload.get("terms", ""),
                    payload.get("source", ""),
                    payload.get("source_type", "官网通知"),
                    payload.get("owner", ""),
                    payload.get("co_owner", ""),
                    payload.get("scope", "全体在校学生"),
                    payload.get("effective_date", ""),
                    payload.get("expiry_date", ""),
                    payload.get("status", "已发布"),
                    payload["operator"],
                    timestamp,
                    timestamp,
                ),
            )
            connection.execute(
                """
                INSERT INTO audit_log (target_type, target_id, action, actor, note, created_at)
                VALUES ('knowledge', ?, '新增条目', ?, ?, ?)
                """,
                (entry_id, payload["operator"], payload.get("note") or payload["question"][:60], timestamp),
            )
            created = connection.execute(
                "SELECT * FROM kb_custom_entries WHERE entry_id = ?", (entry_id,)
            ).fetchone()
        return dict(created)

    def update_knowledge_entry(self, entry_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        timestamp = now_iso()
        with self._connect() as connection:
            custom = connection.execute(
                "SELECT * FROM kb_custom_entries WHERE entry_id = ?", (entry_id,)
            ).fetchone()
            if custom is not None:
                new_status = payload.get("status") or custom["status"]
                new_version = int(custom["version"]) + 1
                connection.execute(
                    """
                    UPDATE kb_custom_entries
                    SET question = ?, answer = ?, category = ?, terms = ?, source = ?,
                        source_type = ?, owner = ?, co_owner = ?, scope = ?,
                        effective_date = ?, expiry_date = ?, status = ?, version = ?,
                        operator = ?, updated_at = ?
                    WHERE entry_id = ?
                    """,
                    (
                        payload["question"],
                        payload["answer"],
                        payload["category"],
                        payload.get("terms", ""),
                        payload.get("source", ""),
                        payload.get("source_type", "官网通知"),
                        payload.get("owner", ""),
                        payload.get("co_owner", ""),
                        payload.get("scope", "全体在校学生"),
                        payload.get("effective_date", ""),
                        payload.get("expiry_date", ""),
                        new_status,
                        new_version,
                        payload["operator"],
                        timestamp,
                        entry_id,
                    ),
                )
            else:
                existing_edit = connection.execute(
                    "SELECT version_bump FROM kb_entry_edits WHERE entry_id = ?", (entry_id,)
                ).fetchone()
                version_bump = (int(existing_edit["version_bump"]) + 1) if existing_edit else 1
                fields = {
                    "标准问法": payload["question"],
                    "答案正文": payload["answer"],
                    "所属分类": payload["category"],
                    "关联词条": payload.get("terms", ""),
                    "来源": payload.get("source", ""),
                    "来源类型": payload.get("source_type", "官网通知"),
                    "主责部门": payload.get("owner", ""),
                    "协办部门": payload.get("co_owner") or None,
                    "适用范围": payload.get("scope", "全体在校学生"),
                    "生效日期": payload.get("effective_date") or None,
                    "失效日期": payload.get("expiry_date") or None,
                    "更新时间": timestamp[:10],
                }
                connection.execute(
                    """
                    INSERT INTO kb_entry_edits (entry_id, fields_json, version_bump, operator, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(entry_id) DO UPDATE SET
                        fields_json = excluded.fields_json,
                        version_bump = excluded.version_bump,
                        operator = excluded.operator,
                        updated_at = excluded.updated_at
                    """,
                    (entry_id, json.dumps(fields, ensure_ascii=False), version_bump, payload["operator"], timestamp),
                )
                if payload.get("status"):
                    connection.execute(
                        """
                        INSERT INTO kb_reviews (entry_id, status, reviewer, note, reviewed_at)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(entry_id) DO UPDATE SET
                            status = excluded.status,
                            reviewer = excluded.reviewer,
                            note = excluded.note,
                            reviewed_at = excluded.reviewed_at
                        """,
                        (entry_id, payload["status"], payload["operator"], payload.get("note") or "编辑更新条目", timestamp),
                    )
            connection.execute(
                """
                INSERT INTO audit_log (target_type, target_id, action, actor, note, created_at)
                VALUES ('knowledge', ?, '编辑条目', ?, ?, ?)
                """,
                (entry_id, payload["operator"], payload.get("note") or "更新条目内容", timestamp),
            )
        return {"entry_id": entry_id, "updated_at": timestamp}

    def delete_knowledge_entry(self, entry_id: str, operator: str, note: str = "") -> dict[str, Any]:
        timestamp = now_iso()
        with self._connect() as connection:
            custom = connection.execute(
                "SELECT entry_id FROM kb_custom_entries WHERE entry_id = ?", (entry_id,)
            ).fetchone()
            if custom is not None:
                connection.execute("DELETE FROM kb_custom_entries WHERE entry_id = ?", (entry_id,))
            else:
                connection.execute(
                    """
                    INSERT INTO kb_deleted_entries (entry_id, operator, note, deleted_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(entry_id) DO UPDATE SET
                        operator = excluded.operator,
                        note = excluded.note,
                        deleted_at = excluded.deleted_at
                    """,
                    (entry_id, operator, note, timestamp),
                )
            connection.execute(
                """
                INSERT INTO audit_log (target_type, target_id, action, actor, note, created_at)
                VALUES ('knowledge', ?, '删除条目', ?, ?, ?)
                """,
                (entry_id, operator, note or "管理员删除知识条目", timestamp),
            )
        return {"entry_id": entry_id, "deleted": True, "deleted_at": timestamp}

    def review_knowledge(self, entry_id: str, status: str, reviewer: str, note: str) -> dict[str, Any]:
        timestamp = now_iso()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO kb_reviews (entry_id, status, reviewer, note, reviewed_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(entry_id) DO UPDATE SET
                    status = excluded.status,
                    reviewer = excluded.reviewer,
                    note = excluded.note,
                    reviewed_at = excluded.reviewed_at
                """,
                (entry_id, status, reviewer, note, timestamp),
            )
            connection.execute(
                """
                INSERT INTO audit_log (target_type, target_id, action, actor, note, created_at)
                VALUES ('knowledge', ?, ?, ?, ?, ?)
                """,
                (entry_id, status, reviewer, note, timestamp),
            )
            row = connection.execute(
                "SELECT * FROM kb_reviews WHERE entry_id = ?", (entry_id,)
            ).fetchone()
        return dict(row)

    def list_answers(self, status: str = "") -> list[dict[str, Any]]:
        where = "WHERE a.status = ?" if status else ""
        parameters = [status] if status else []
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT a.*, q.question, q.features_json, q.ask_count, q.status AS question_status
                FROM answers a
                JOIN questions q ON q.id = a.question_id
                {where}
                ORDER BY
                    CASE a.status WHEN '待审核' THEN 0 WHEN '退回修订' THEN 1 ELSE 2 END,
                    a.id DESC
                """,
                parameters,
            ).fetchall()
        results = []
        for row in rows:
            item = self._answer(row)
            item["question"] = row["question"]
            item["question_status"] = row["question_status"]
            item["ask_count"] = row["ask_count"]
            item["features"] = json.loads(row["features_json"])
            results.append(item)
        return results

    def review_answer(
        self,
        answer_id: int,
        decision: str,
        reviewer: str,
        note: str,
    ) -> dict[str, Any]:
        timestamp = now_iso()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT a.*, q.question, q.features_json
                FROM answers a
                JOIN questions q ON q.id = a.question_id
                WHERE a.id = ?
                """,
                (answer_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError("答案不存在")
            status = ANSWER_DECISION_STATUS[decision]
            connection.execute(
                """
                UPDATE answers
                SET status = ?, reviewer = ?, review_note = ?, reviewed_at = ?
                WHERE id = ?
                """,
                (status, reviewer, note, timestamp, answer_id),
            )
            entry_id = None
            if decision == "approve":
                connection.execute(
                    """
                    UPDATE answers
                    SET status = '已被替代', reviewer = ?, review_note = ?, reviewed_at = ?
                    WHERE question_id = ? AND status = '已通过' AND id != ?
                    """,
                    (reviewer, f"已被答案 A-{answer_id:04d} 替代", timestamp, row["question_id"], answer_id),
                )
                features = json.loads(row["features_json"])
                category = features["category"]["label"]
                scope = "、".join(features.get("audience") or []) or "待确认"
                terms = "、".join(entity["name"] for entity in features.get("entities", []))
                existing = connection.execute(
                    "SELECT entry_id, version FROM knowledge_extensions WHERE question_id = ?",
                    (row["question_id"],),
                ).fetchone()
                if existing:
                    entry_id = existing["entry_id"]
                    version = existing["version"] + 1
                    connection.execute(
                        """
                        UPDATE knowledge_extensions
                        SET answer_id = ?, answer = ?, category = ?, scope = ?, terms = ?,
                            source = ?, source_type = ?, owner = ?, status = '已发布', version = ?,
                            reviewer = ?, updated_at = ?
                        WHERE question_id = ?
                        """,
                        (
                            answer_id, row["content"], category, scope, terms, row["source"],
                            row["source_type"], row["owner"], version, reviewer, timestamp,
                            row["question_id"],
                        ),
                    )
                else:
                    entry_id = f"CM-{answer_id:04d}"
                    connection.execute(
                        """
                        INSERT INTO knowledge_extensions
                            (entry_id, question_id, answer_id, question, answer, category, scope,
                             terms, source, source_type, owner, reviewer, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            entry_id, row["question_id"], answer_id, row["question"], row["content"],
                            category, scope, terms, row["source"], row["source_type"], row["owner"],
                            reviewer, timestamp, timestamp,
                        ),
                    )
            else:
                connection.execute(
                    """
                    UPDATE knowledge_extensions
                    SET status = ?, reviewer = ?, updated_at = ?
                    WHERE question_id = ? AND answer_id = ?
                    """,
                    (status, reviewer, timestamp, row["question_id"], answer_id),
                )
            self._recalculate_question(connection, row["question_id"], timestamp)
            connection.execute(
                """
                INSERT INTO audit_log (target_type, target_id, action, actor, note, created_at)
                VALUES ('answer', ?, ?, ?, ?, ?)
                """,
                (str(answer_id), status, reviewer, note, timestamp),
            )
            updated = connection.execute("SELECT * FROM answers WHERE id = ?", (answer_id,)).fetchone()
        result = self._answer(updated)
        result["entry_id"] = entry_id
        return result

    # ── Knowledge Answer Feedback (FR-07) ──────────────────────────

    def submit_feedback(
        self,
        entry_id: str,
        voter_key: str,
        helpful: bool,
        reason: str = "",
    ) -> dict[str, Any]:
        timestamp = now_iso()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO knowledge_feedback (entry_id, voter_key, helpful, reason, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(entry_id, voter_key) DO UPDATE SET
                    helpful = excluded.helpful,
                    reason = excluded.reason,
                    updated_at = excluded.updated_at
                """,
                (entry_id, voter_key, 1 if helpful else 0, reason, timestamp),
            )
        stats = self.get_feedback_stats(entry_id)
        stats["entry_id"] = entry_id
        stats["user_helpful"] = helpful
        return stats

    def get_feedback_stats(self, entry_id: str) -> dict[str, int]:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN helpful = 1 THEN 1 ELSE 0 END), 0) AS helpful,
                    COALESCE(SUM(CASE WHEN helpful = 0 THEN 1 ELSE 0 END), 0) AS unhelpful
                FROM knowledge_feedback
                WHERE entry_id = ?
                """,
                (entry_id,),
            ).fetchone()
        return {"helpful": row["helpful"], "unhelpful": row["unhelpful"]}

    def get_all_feedback_stats(self) -> dict[str, dict[str, int]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT
                    entry_id,
                    COALESCE(SUM(CASE WHEN helpful = 1 THEN 1 ELSE 0 END), 0) AS helpful,
                    COALESCE(SUM(CASE WHEN helpful = 0 THEN 1 ELSE 0 END), 0) AS unhelpful
                FROM knowledge_feedback
                GROUP BY entry_id
                """
            ).fetchall()
        return {row["entry_id"]: {"helpful": row["helpful"], "unhelpful": row["unhelpful"]} for row in rows}

    # ── Human Handoff Tickets (FR-04, FR-05, FR-06, SM-01) ─────────

    def create_handoff(
        self,
        question: str,
        requester: str = "匿名同学",
        contact: str = "",
        context: str = "",
        related_entry_id: str = "",
    ) -> dict[str, Any]:
        timestamp = now_iso()
        token = secrets.token_urlsafe(18)
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO handoff_tickets
                    (access_token, requester, contact, question, context, related_entry_id, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, '待人工', ?, ?)
                """,
                (token, requester, contact, question, context, related_entry_id, timestamp, timestamp),
            )
            ticket_id = cursor.lastrowid
            connection.execute(
                """
                INSERT INTO handoff_messages (ticket_id, role, sender, content, created_at)
                VALUES (?, 'user', ?, ?, ?)
                """,
                (ticket_id, requester, question + (f"\n补充背景：{context}" if context else ""), timestamp),
            )
            connection.execute(
                """
                INSERT INTO audit_log (target_type, target_id, action, actor, note, created_at)
                VALUES ('handoff', ?, '待人工', ?, ?, ?)
                """,
                (f"T-{ticket_id:04d}", requester, "提交人工协助请求", timestamp),
            )
            row = connection.execute("SELECT * FROM handoff_tickets WHERE id = ?", (ticket_id,)).fetchone()
            messages = connection.execute(
                "SELECT * FROM handoff_messages WHERE ticket_id = ? ORDER BY id ASC", (ticket_id,)
            ).fetchall()
        result = self._ticket_summary(row, include_token=True)
        result["messages"] = [dict(msg) for msg in messages]
        return result

    def get_handoff(
        self,
        ticket_id: int,
        *,
        access_token: str | None = None,
        require_token: bool = True,
    ) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM handoff_tickets WHERE id = ?", (ticket_id,)).fetchone()
            if row is None:
                raise NotFoundError("人工协助工单不存在")
            if require_token:
                if not access_token or not hmac.compare_digest(row["access_token"], access_token):
                    raise ForbiddenError("无权查看该工单，请核对工单访问凭证")
            messages = connection.execute(
                "SELECT * FROM handoff_messages WHERE ticket_id = ? ORDER BY id ASC", (ticket_id,)
            ).fetchall()
        result = self._ticket_summary(row, include_token=False)
        result["messages"] = [dict(msg) for msg in messages]
        return result

    def add_handoff_supplement(
        self,
        ticket_id: int,
        access_token: str,
        sender: str,
        content: str,
    ) -> dict[str, Any]:
        timestamp = now_iso()
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM handoff_tickets WHERE id = ?", (ticket_id,)).fetchone()
            if row is None:
                raise NotFoundError("人工协助工单不存在")
            if not hmac.compare_digest(row["access_token"], access_token):
                raise ForbiddenError("无权操作该工单")
            if row["status"] == "已关闭":
                raise ConflictError("该工单已关闭，如需继续咨询请提交新工单")
            connection.execute(
                """
                INSERT INTO handoff_messages (ticket_id, role, sender, content, created_at)
                VALUES (?, 'user', ?, ?, ?)
                """,
                (ticket_id, sender, content, timestamp),
            )
            connection.execute(
                "UPDATE handoff_tickets SET updated_at = ? WHERE id = ?",
                (timestamp, ticket_id),
            )
        return self.get_handoff(ticket_id, access_token=access_token, require_token=True)

    def close_handoff_by_user(self, ticket_id: int, access_token: str, note: str = "") -> dict[str, Any]:
        timestamp = now_iso()
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM handoff_tickets WHERE id = ?", (ticket_id,)).fetchone()
            if row is None:
                raise NotFoundError("人工协助工单不存在")
            if not hmac.compare_digest(row["access_token"], access_token):
                raise ForbiddenError("无权关闭该工单")
            connection.execute(
                "UPDATE handoff_tickets SET status = '已关闭', updated_at = ? WHERE id = ?",
                (timestamp, ticket_id),
            )
            if note:
                connection.execute(
                    """
                    INSERT INTO handoff_messages (ticket_id, role, sender, content, created_at)
                    VALUES (?, 'system', '系统', ?, ?)
                    """,
                    (ticket_id, f"用户结束会话：{note}", timestamp),
                )
            connection.execute(
                """
                INSERT INTO audit_log (target_type, target_id, action, actor, note, created_at)
                VALUES ('handoff', ?, '已关闭', ?, ?, ?)
                """,
                (f"T-{ticket_id:04d}", row["requester"], note or "用户结束会话", timestamp),
            )
        return self.get_handoff(ticket_id, access_token=access_token, require_token=True)

    def list_handoffs(self, status: str = "", query: str = "") -> list[dict[str, Any]]:
        clauses = []
        parameters: list[Any] = []
        if status:
            clauses.append("t.status = ?")
            parameters.append(status)
        if query:
            clauses.append("(t.question LIKE ? OR t.requester LIKE ?)")
            parameters.extend([f"%{query}%", f"%{query}%"])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT t.*, COUNT(m.id) AS message_count
                FROM handoff_tickets t
                LEFT JOIN handoff_messages m ON m.ticket_id = t.id
                {where}
                GROUP BY t.id
                ORDER BY
                    CASE t.status
                        WHEN '待人工' THEN 0
                        WHEN '人工处理中' THEN 1
                        WHEN '已答复' THEN 2
                        ELSE 3
                    END,
                    t.updated_at DESC
                """,
                parameters,
            ).fetchall()
        return [self._ticket_summary(row, include_token=False) for row in rows]

    def handle_handoff_action(
        self,
        ticket_id: int,
        action: str,
        operator: str,
        content: str = "",
        basis: str = "",
    ) -> dict[str, Any]:
        timestamp = now_iso()
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM handoff_tickets WHERE id = ?", (ticket_id,)).fetchone()
            if row is None:
                raise NotFoundError("人工协助工单不存在")
            current_status = row["status"]
            if current_status == "已关闭":
                raise ConflictError("该工单已关闭，无法继续操作")

            if action == "claim":
                if current_status != "待人工":
                    raise ConflictError("只有“待人工”状态的工单可以接单")
                new_status = "人工处理中"
                msg_content = content or f"咨询人员 {operator} 已接单处理。"
                msg_role = "system"
                audit_note = "接单处理"
            elif action == "request_info":
                new_status = "人工处理中"
                msg_content = content
                msg_role = "agent"
                audit_note = f"要求补充信息：{content[:80]}"
            elif action == "reply":
                new_status = "已答复"
                msg_content = content
                msg_role = "agent"
                audit_note = f"人工回复（依据：{basis or '未填写'}）"
            elif action == "close":
                new_status = "已关闭"
                msg_content = content or f"咨询人员 {operator} 结束了本次人工协助。"
                msg_role = "system"
                audit_note = content or "人工结束处理"
            else:
                raise ConflictError("不支持的操作类型")

            connection.execute(
                """
                UPDATE handoff_tickets
                SET status = ?, assignee = ?, basis = CASE WHEN ? != '' THEN ? ELSE basis END, updated_at = ?
                WHERE id = ?
                """,
                (new_status, operator, basis, basis, timestamp, ticket_id),
            )
            connection.execute(
                """
                INSERT INTO handoff_messages (ticket_id, role, sender, content, basis, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (ticket_id, msg_role, operator, msg_content, basis, timestamp),
            )
            connection.execute(
                """
                INSERT INTO audit_log (target_type, target_id, action, actor, note, created_at)
                VALUES ('handoff', ?, ?, ?, ?, ?)
                """,
                (f"T-{ticket_id:04d}", new_status, operator, audit_note, timestamp),
            )
        return self.get_handoff(ticket_id, require_token=False)

    # ── Student Q&A History (Teacher View) ─────────────────────────

    def record_qa_history(
        self,
        *,
        session_id: str,
        question: str,
        status: str,
        matched_entry_id: str = "",
        matched_question: str = "",
        matched_version: str = "",
        answer_excerpt: str = "",
        category: str = "",
        score: float = 0.0,
        has_sensitive: bool = False,
        pool_question_id: int | None = None,
    ) -> dict[str, Any]:
        timestamp = now_iso()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO qa_history
                    (session_id, question, status, matched_entry_id, matched_question,
                     matched_version, answer_excerpt, category, score, has_sensitive,
                     pool_question_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    question,
                    status,
                    matched_entry_id,
                    matched_question,
                    matched_version,
                    answer_excerpt[:800],
                    category,
                    score,
                    1 if has_sensitive else 0,
                    pool_question_id,
                    timestamp,
                ),
            )
            row = connection.execute(
                "SELECT * FROM qa_history WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return self._qa_history_row(row)

    @staticmethod
    def _qa_history_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["has_sensitive"] = bool(item["has_sensitive"])
        item["id_label"] = f"H-{item['id']:04d}"
        item["session_label"] = f"S-{item['session_id'][:6]}" if item["session_id"] else "单次提问"
        return item

    def list_qa_history(
        self,
        status: str = "",
        category: str = "",
        query: str = "",
        limit: int = 100,
    ) -> dict[str, Any]:
        clauses = []
        parameters: list[Any] = []
        if status:
            clauses.append("status = ?")
            parameters.append(status)
        if category:
            clauses.append("category = ?")
            parameters.append(category)
        if query:
            clauses.append("(question LIKE ? OR matched_question LIKE ? OR matched_entry_id LIKE ? OR session_id LIKE ?)")
            like = f"%{query}%"
            parameters.extend([like, like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as connection:
            summary_row = connection.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    COALESCE(SUM(CASE WHEN status = 'matched' THEN 1 ELSE 0 END), 0) AS matched,
                    COALESCE(SUM(CASE WHEN status = 'ambiguous' THEN 1 ELSE 0 END), 0) AS ambiguous,
                    COALESCE(SUM(CASE WHEN status = 'not_found' THEN 1 ELSE 0 END), 0) AS not_found,
                    COALESCE(SUM(CASE WHEN has_sensitive = 1 THEN 1 ELSE 0 END), 0) AS sensitive_count
                FROM qa_history
                """
            ).fetchone()
            rows = connection.execute(
                f"SELECT * FROM qa_history {where} ORDER BY id DESC LIMIT ?",
                [*parameters, limit],
            ).fetchall()
        total = summary_row["total"]
        matched = summary_row["matched"]
        return {
            "summary": {
                "total": total,
                "matched": matched,
                "ambiguous": summary_row["ambiguous"],
                "not_found": summary_row["not_found"],
                "sensitive_count": summary_row["sensitive_count"],
                "hit_rate": round(matched / total * 100, 1) if total else 0.0,
            },
            "items": [self._qa_history_row(row) for row in rows],
        }

    # ── Stats & Audit ──────────────────────────────────────────────

    def stats(self) -> dict[str, Any]:
        with self._connect() as connection:
            question_counts = {
                row["status"]: row["count"]
                for row in connection.execute(
                    "SELECT status, COUNT(*) AS count FROM questions GROUP BY status"
                )
            }
            answer_counts = {
                row["status"]: row["count"]
                for row in connection.execute(
                    "SELECT status, COUNT(*) AS count FROM answers GROUP BY status"
                )
            }
            handoff_counts = {
                row["status"]: row["count"]
                for row in connection.execute(
                    "SELECT status, COUNT(*) AS count FROM handoff_tickets GROUP BY status"
                )
            }
            extension_count = connection.execute(
                "SELECT COUNT(*) FROM knowledge_extensions"
            ).fetchone()[0]
            feedback_row = connection.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN helpful = 1 THEN 1 ELSE 0 END), 0) AS helpful,
                    COALESCE(SUM(CASE WHEN helpful = 0 THEN 1 ELSE 0 END), 0) AS unhelpful
                FROM knowledge_feedback
                """
            ).fetchone()
            qa_total = connection.execute("SELECT COUNT(*) FROM qa_history").fetchone()[0]
        return {
            "questions": question_counts,
            "answers": answer_counts,
            "handoffs": handoff_counts,
            "extensions": extension_count,
            "open_questions": sum(question_counts.get(status, 0) for status in OPEN_QUESTION_STATUSES),
            "open_handoffs": handoff_counts.get("待人工", 0) + handoff_counts.get("人工处理中", 0),
            "qa_total": qa_total,
            "feedback": {"helpful": feedback_row["helpful"], "unhelpful": feedback_row["unhelpful"]},
        }

    def recent_audit(self, limit: int = 30, target_type: str = "") -> list[dict[str, Any]]:
        clauses = []
        parameters: list[Any] = []
        if target_type:
            clauses.append("target_type = ?")
            parameters.append(target_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        parameters.append(limit)
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM audit_log {where} ORDER BY id DESC LIMIT ?",
                parameters,
            ).fetchall()
        return [dict(row) for row in rows]
