from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
STATIC_DIR = ROOT_DIR / "static"
KB_PATH = DATA_DIR / "校级知识库_修订版.json"
DICTIONARY_PATH = DATA_DIR / "校级关键词词典.json"
DEFAULT_DB_PATH = DATA_DIR / "community.db"

SOURCE_TYPES = frozenset({"官网通知", "官网FAQ", "内网通知", "实机截图", "学生经验", "其他"})
OPEN_QUESTION_STATUSES = frozenset({"待回答", "待审核"})
SEARCHABLE_STATUSES = frozenset({"待审核", "已发布"})
EXCLUDED_STATUSES = frozenset({"已过期", "不采用", "退回修订", "草稿"})
HANDOFF_STATUSES = frozenset({"待人工", "人工处理中", "已答复", "已关闭"})

DECISION_STATUS = {
    "publish": "已发布",
    "pending": "待审核",
    "revise": "退回修订",
    "reject": "不采用",
    "expire": "已过期",
}

ANSWER_DECISION_STATUS = {
    "approve": "已通过",
    "revise": "退回修订",
    "reject": "不采用",
    "withdraw": "已撤回",
}


@dataclass(frozen=True)
class Settings:
    app_title: str = "宁大校园事务问答"
    app_version: str = "1.2.0"
    db_path: Path = DEFAULT_DB_PATH
    review_key: str = ""
    enable_docs: bool = True

    @classmethod
    def from_env(cls, db_path: Path | str | None = None, review_key: str | None = None) -> "Settings":
        resolved_db = Path(db_path) if db_path is not None else Path(os.getenv("CAMPUS_DB_PATH", DEFAULT_DB_PATH))
        resolved_key = review_key if review_key is not None else os.getenv("CAMPUS_REVIEW_KEY", "")
        enable_docs = os.getenv("CAMPUS_ENABLE_DOCS", "1").lower() not in {"0", "false", "no"}
        return cls(
            db_path=resolved_db,
            review_key=resolved_key,
            enable_docs=enable_docs,
        )
