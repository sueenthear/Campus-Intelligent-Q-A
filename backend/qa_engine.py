from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from backend.config import (
    DATA_DIR,
    DICTIONARY_PATH,
    EXCLUDED_STATUSES,
    KB_PATH,
    ROOT_DIR,
    SEARCHABLE_STATUSES,
)

ROOT = ROOT_DIR
IGNORED_CHARS = re.compile(r"[\s，。！？、；：,.!?;:'\"“”‘’（）()【】\[\]《》<>·\-—_/]+")

INTENT_PATTERNS = [
    ("故障处理", ["怎么办", "进不去", "不了", "失败", "无效", "异常", "丢了", "忘了", "刷不了", "无法"]),
    ("地点入口", ["哪里", "在哪", "哪儿", "入口", "位置", "怎么进", "在哪里"]),
    ("时间安排", ["什么时候", "何时", "时间", "日期", "截止", "多久", "几轮", "几号"]),
    ("金额标准", ["多少钱", "金额", "名额", "标准", "费用", "额度"]),
    ("条件资格", ["条件", "资格", "哪些情况", "谁可以", "适用", "对象"]),
    ("联系方式", ["电话", "联系", "热线", "找谁", "邮箱"]),
    ("规则说明", ["能不能", "是否可以", "能否", "是否", "区别", "兼得", "限制", "规定"]),
    ("定义清单", ["是什么", "有哪些", "包括", "含义"]),
    ("办理流程", ["怎么", "如何", "怎样", "办理", "申请", "操作", "流程", "申报", "预约"]),
]

AUDIENCE_PATTERNS = [
    ("本科生", ["本科生", "本科"]),
    ("研究生", ["研究生", "硕士", "博士"]),
    ("在校学生", ["在校学生", "学生", "同学"]),
    ("教职工", ["教职工", "教师", "老师", "职工"]),
    ("毕业生", ["毕业生", "毕业"]),
    ("港澳台学生", ["港澳台"]),
    ("留学生", ["留学生", "国际学生"]),
    ("新生", ["新生", "入学"]),
]

RISK_PATTERNS = [
    ("账号与隐私", "high", ["密码", "账号", "身份", "证件", "身份证", "登录", "人脸", "照片"]),
    ("财务与资助", "high", ["学费", "缴费", "金额", "费用", "补助", "奖学金", "助学金", "退款", "余额", "充值", "贷款"]),
    ("学业规则", "medium", ["成绩", "考试", "补考", "重修", "选课", "转专业", "绩点", "课程", "缓考"]),
    ("时效敏感", "medium", ["截止", "什么时候", "时间", "日期", "学期", "学年", "多久"]),
    ("门禁与权限", "medium", ["门禁", "校园码", "挂失", "刷脸", "权限", "未授权"]),
    ("健康与资格", "medium", ["身体", "疾病", "免测", "保健", "体检", "医疗"]),
    ("权益与争议", "medium", ["异议", "投诉", "意见", "反馈", "申诉"]),
]

CATEGORY_KEYWORDS = {
    "教务学业": ["选课", "课程", "考试", "成绩", "补考", "重修", "缓考", "转专业", "课表", "校历", "体测", "绩点", "教务"],
    "学生事务": ["奖学金", "助学金", "请假", "证明", "住宿", "意见", "学生事务", "资助"],
    "系统入口": ["登录", "账号", "密码", "App", "系统", "入口", "平台", "激活"],
    "缴费校园卡": ["一卡通", "校园卡", "充值", "缴费", "学费", "电费", "热水", "余额"],
    "宿舍生活": ["宿舍", "住宿", "报修", "空调", "门禁", "热水", "公寓"],
    "时间节点": ["什么时候", "时间", "日期", "截止", "开学", "放假", "寒假", "暑假", "校历"],
}

TIME_PATTERN = re.compile(
    r"20\d{2}年?|\d{1,2}月\d{1,2}日|\d{1,2}月|第[一二三四五六七八九十\d]+周|"
    r"\d{1,2}[:：]\d{2}|学期|学年|寒假|暑假|截止|什么时候|何时|时间|日期"
)


def normalize(text: str) -> str:
    return IGNORED_CHARS.sub("", text).casefold()


def split_aliases(value: Any) -> list[str]:
    if not isinstance(value, str):
        return []
    return [part.strip() for part in re.split(r"[、，,；;|]", value) if part.strip()]


def unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))


class FeatureExtractor:
    """Turns a question into deterministic, reviewable features."""

    def __init__(self, dictionary_items: list[dict[str, Any]]):
        self.dictionary_items = dictionary_items
        self.alias_records: dict[str, dict[str, str]] = {}
        for item in dictionary_items:
            canonical = item.get("词条", "")
            names = [canonical, item.get("标准名", "")]
            names.extend(split_aliases(item.get("别名（顿号隔开）")))
            for name in names:
                key = normalize(name)
                if len(key) < 2 or not canonical:
                    continue
                self.alias_records[key] = {
                    "name": canonical,
                    "type": item.get("所属分类", "未分类"),
                    "matched": name,
                }
        self.alias_keys = sorted(self.alias_records, key=len, reverse=True)

    def _entities(self, normalized_question: str) -> list[dict[str, str]]:
        occupied = [False] * len(normalized_question)
        entities: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for alias in self.alias_keys:
            start = normalized_question.find(alias)
            while start != -1:
                end = start + len(alias)
                if not any(occupied[start:end]):
                    record = self.alias_records[alias]
                    identity = (record["name"], record["type"])
                    if identity not in seen:
                        entities.append(record)
                        seen.add(identity)
                    occupied[start:end] = [True] * len(alias)
                start = normalized_question.find(alias, start + 1)
        return entities

    def _intents(self, question: str) -> list[dict[str, Any]]:
        scored = []
        for label, patterns in INTENT_PATTERNS:
            evidence = [pattern for pattern in patterns if pattern.casefold() in question.casefold()]
            if evidence:
                scored.append({"label": label, "score": len(evidence), "evidence": evidence})
        scored.sort(key=lambda item: (-item["score"], [p[0] for p in INTENT_PATTERNS].index(item["label"])))
        if not scored:
            return [{"label": "一般咨询", "score": 0, "evidence": []}]
        return scored[:2]

    def _category(self, question: str, entities: list[dict[str, str]], entry: dict[str, Any] | None) -> dict[str, Any]:
        if entry and entry.get("所属分类"):
            return {"label": entry["所属分类"], "confidence": 1.0, "evidence": ["知识库分类"]}

        scores: dict[str, int] = {}
        evidence: dict[str, list[str]] = {}
        for entity in entities:
            category = entity["type"]
            if category in CATEGORY_KEYWORDS:
                scores[category] = scores.get(category, 0) + 3
                evidence.setdefault(category, []).append(entity["name"])
        for category, keywords in CATEGORY_KEYWORDS.items():
            matched = [keyword for keyword in keywords if keyword.casefold() in question.casefold()]
            if matched:
                scores[category] = scores.get(category, 0) + len(matched) * 2
                evidence.setdefault(category, []).extend(matched)
        if not scores:
            return {"label": "待分类", "confidence": 0.0, "evidence": []}
        label = max(scores, key=lambda item: (scores[item], item == "时间节点"))
        confidence = min(0.95, 0.45 + scores[label] * 0.1)
        return {"label": label, "confidence": round(confidence, 2), "evidence": unique(evidence[label])}

    def extract(
        self,
        question: str,
        entry: dict[str, Any] | None = None,
        today: date | None = None,
    ) -> dict[str, Any]:
        entry = entry or {}
        today = today or date.today()
        normalized_question = normalize(question)
        entities = self._entities(normalized_question)
        intents = self._intents(question)
        category = self._category(question, entities, entry)
        audience = [
            label for label, patterns in AUDIENCE_PATTERNS
            if any(pattern in question for pattern in patterns)
        ]
        time_signals = unique(TIME_PATTERN.findall(question))
        terms = split_aliases(entry.get("关联词条"))
        risks: list[dict[str, str]] = []
        for label, level, patterns in RISK_PATTERNS:
            evidence = [pattern for pattern in patterns if pattern in question]
            if evidence:
                risks.append({"label": label, "level": level, "evidence": "、".join(evidence)})

        missing_fields: list[str] = []
        if not entry:
            missing_fields.extend(["答案", "来源", "主责部门"])
        else:
            if not entry.get("答案正文"):
                missing_fields.append("答案")
            if not entry.get("来源"):
                missing_fields.append("来源")
            if not entry.get("主责部门"):
                missing_fields.append("主责部门")
            if not entry.get("生效日期"):
                missing_fields.append("生效日期")
        if entry.get("状态") == "待审核":
            risks.append({"label": "内容待审核", "level": "medium", "evidence": "状态"})
        if entry.get("来源类型") == "学生经验":
            risks.append({"label": "学生经验来源", "level": "medium", "evidence": "来源类型"})
        if entry.get("状态") == "已过期":
            risks.append({"label": "内容已过期", "level": "high", "evidence": "状态"})
        expiry = entry.get("失效日期")
        if expiry:
            try:
                if date.fromisoformat(expiry) < today:
                    risks.append({"label": "已过失效日期", "level": "high", "evidence": expiry})
            except ValueError:
                risks.append({"label": "失效日期格式异常", "level": "medium", "evidence": str(expiry)})
        if missing_fields:
            risks.append(
                {
                    "label": "字段不完整",
                    "level": "high" if "答案" in missing_fields else "medium",
                    "evidence": "、".join(missing_fields),
                }
            )

        priority_score = sum(3 if risk["level"] == "high" else 2 for risk in risks)
        priority = "high" if any(risk["level"] == "high" for risk in risks) else "medium" if risks else "low"
        return {
            "normalized": normalized_question,
            "entities": entities,
            "intents": intents,
            "category": category,
            "audience": audience or ([entry.get("适用范围")] if entry.get("适用范围") else []),
            "time_signals": time_signals,
            "terms": terms,
            "risks": risks,
            "quality": {
                "status": entry.get("状态") or "待回答",
                "source_type": entry.get("来源类型"),
                "has_source": bool(entry.get("来源")),
                "missing_fields": missing_fields,
                "priority": priority,
                "priority_score": priority_score,
            },
        }


class CampusSearch:
    def __init__(
        self,
        kb_path: Path = KB_PATH,
        dictionary_path: Path = DICTIONARY_PATH,
        extractor: FeatureExtractor | None = None,
    ):
        with kb_path.open("r", encoding="utf-8") as file:
            kb_data = json.load(file)
        with dictionary_path.open("r", encoding="utf-8") as file:
            dictionary_data = json.load(file)

        self.entries = kb_data["校级知识库"]
        self.dictionary_items = dictionary_data["校级词典"]
        self.extractor = extractor or FeatureExtractor(self.dictionary_items)
        self.aliases: dict[str, str] = {}
        for item in self.dictionary_items:
            canonical = item.get("词条", "")
            names = [canonical, item.get("标准名", "")]
            names.extend(split_aliases(item.get("别名（顿号隔开）")))
            for name in names:
                key = normalize(name)
                if key and canonical:
                    self.aliases[key] = canonical
        self.alias_keys = sorted(self.aliases, key=len, reverse=True)

    @staticmethod
    def _extension_entry(extension: dict[str, Any]) -> dict[str, Any]:
        return {
            "问题ID": extension["entry_id"],
            "标准问法": extension["question"],
            "关联词条": extension.get("terms", ""),
            "所属分类": extension.get("category", "待分类"),
            "答案正文": extension["answer"],
            "来源": extension.get("source", ""),
            "来源类型": extension.get("source_type", "其他"),
            "主责部门": extension.get("owner") or "待确认",
            "协办部门": None,
            "适用范围": extension.get("scope", "待确认"),
            "生效日期": extension.get("effective_date"),
            "失效日期": extension.get("expiry_date"),
            "状态": extension.get("status", "已发布"),
            "版本": f"v{extension.get('version', 1)}.0",
            "审核者": extension.get("reviewer"),
            "更新时间": extension.get("updated_at"),
            "经验提示（非官方，仅供参考）": "社区答案经审核后发布。",
            "附件清单": None,
            "社区来源": True,
        }

    @staticmethod
    def _custom_entry(custom: dict[str, Any]) -> dict[str, Any]:
        return {
            "问题ID": custom["entry_id"],
            "标准问法": custom["question"],
            "关联词条": custom.get("terms", ""),
            "所属分类": custom.get("category", "待分类"),
            "答案正文": custom["answer"],
            "来源": custom.get("source", ""),
            "来源类型": custom.get("source_type", "官网通知"),
            "主责部门": custom.get("owner") or "待确认",
            "协办部门": custom.get("co_owner") or None,
            "适用范围": custom.get("scope") or "全体在校学生",
            "生效日期": custom.get("effective_date") or None,
            "失效日期": custom.get("expiry_date") or None,
            "状态": custom.get("status", "已发布"),
            "版本": f"v{custom.get('version', 1)}.0",
            "审核者": custom.get("operator"),
            "更新时间": (custom.get("updated_at") or "")[:10] or None,
            "经验提示（非官方，仅供参考）": None,
            "附件清单": None,
            "自定义条目": True,
        }

    def compose(
        self,
        overrides: dict[str, dict[str, Any]] | None = None,
        extensions: list[dict[str, Any]] | None = None,
        custom_entries: list[dict[str, Any]] | None = None,
        field_edits: dict[str, dict[str, Any]] | None = None,
        deleted_ids: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        overrides = overrides or {}
        field_edits = field_edits or {}
        deleted_ids = deleted_ids or set()
        entries = []
        for source in self.entries:
            entry_id = source.get("问题ID")
            if entry_id in deleted_ids:
                continue
            entry = dict(source)
            edit = field_edits.get(entry_id)
            if edit:
                entry.update(edit["fields"])
                entry["版本"] = f"v1.{edit['version_bump']}"
                entry["审核者"] = edit["operator"]
            override = overrides.get(entry_id)
            if override:
                entry["状态"] = override["status"]
                entry["审核者"] = override["reviewer"]
                entry["审核意见"] = override["note"]
                entry["审核时间"] = override["reviewed_at"]
            entries.append(entry)
        for custom in custom_entries or []:
            if custom["entry_id"] in deleted_ids:
                continue
            entry = self._custom_entry(custom)
            override = overrides.get(entry["问题ID"])
            if override:
                entry["状态"] = override["status"]
                entry["审核者"] = override["reviewer"]
                entry["审核意见"] = override["note"]
                entry["审核时间"] = override["reviewed_at"]
            entries.append(entry)
        for extension in extensions or []:
            if extension["entry_id"] in deleted_ids:
                continue
            entry = self._extension_entry(extension)
            override = overrides.get(entry["问题ID"])
            if override:
                entry["审核意见"] = override["note"]
                entry["审核时间"] = override["reviewed_at"]
            entries.append(entry)
        return entries

    @staticmethod
    def _is_expired(entry: dict[str, Any], today: date) -> bool:
        if entry.get("状态") in EXCLUDED_STATUSES:
            return True
        expiry = entry.get("失效日期")
        if not expiry:
            return False
        try:
            return date.fromisoformat(expiry) < today
        except ValueError:
            return False

    def _score(self, query: str, entry: dict[str, Any]) -> tuple[float, list[str]]:
        normalized_query = normalize(query)
        expanded_query = normalized_query
        for alias in self.alias_keys:
            if alias in expanded_query:
                expanded_query = expanded_query.replace(alias, normalize(self.aliases[alias]))
        question = normalize(entry.get("标准问法", ""))
        terms = split_aliases(entry.get("关联词条"))
        normalized_terms = [normalize(term) for term in terms if normalize(term)]
        matched_terms = [
            term for term, normalized in zip(terms, normalized_terms)
            if normalized in normalized_query
        ]

        if normalized_query == question:
            return 100.0, matched_terms

        score = max(
            fuzz.ratio(normalized_query, question),
            fuzz.ratio(expanded_query, question),
            fuzz.WRatio(normalized_query, question),
        )
        if len(normalized_query) >= 3:
            score = max(score, fuzz.partial_ratio(normalized_query, question) * 0.84)
        if normalized_terms:
            term_score = max(
                (
                    max(fuzz.ratio(normalized_query, term), fuzz.ratio(expanded_query, term))
                    for term in normalized_terms
                ),
                default=0,
            )
            score = max(score, term_score * 0.85)
        if matched_terms:
            score = max(score, min(88.0, 70.0 + 5.0 * len(matched_terms)))
        return round(score, 1), matched_terms

    def search(
        self,
        query: str,
        limit: int = 3,
        today: date | None = None,
        overrides: dict[str, dict[str, Any]] | None = None,
        extensions: list[dict[str, Any]] | None = None,
        custom_entries: list[dict[str, Any]] | None = None,
        field_edits: dict[str, dict[str, Any]] | None = None,
        deleted_ids: set[str] | None = None,
    ) -> dict[str, Any]:
        query = query.strip()
        if not query:
            return {"status": "empty", "answer": None, "candidates": []}

        today = today or date.today()
        entries = self.compose(overrides, extensions, custom_entries, field_edits, deleted_ids)
        ranked = []
        for entry in entries:
            if entry.get("状态") not in SEARCHABLE_STATUSES or self._is_expired(entry, today):
                continue
            score, matched_terms = self._score(query, entry)
            ranked.append((score, entry, matched_terms))
        ranked.sort(key=lambda item: (-item[0], item[1].get("问题ID", "")))

        candidates = []
        for score, entry, matched_terms in ranked[:limit]:
            if score < 52:
                continue
            features = self.extractor.extract(entry.get("标准问法", ""), entry, today)
            candidates.append(
                {
                    "id": entry.get("问题ID"),
                    "question": entry.get("标准问法"),
                    "category": entry.get("所属分类"),
                    "status": entry.get("状态"),
                    "score": score,
                    "matched_terms": matched_terms,
                    "features": features,
                }
            )
        if not candidates:
            return {"status": "not_found", "answer": None, "candidates": []}

        best_score, best, matched_terms = ranked[0]
        second_score = ranked[1][0] if len(ranked) > 1 else 0
        if best_score >= 82 and best_score - second_score >= 7:
            answer = {
                "id": best.get("问题ID"),
                "question": best.get("标准问法"),
                "text": best.get("答案正文"),
                "category": best.get("所属分类"),
                "status": best.get("状态"),
                "scope": best.get("适用范围"),
                "effective_date": best.get("生效日期"),
                "expiry_date": best.get("失效日期"),
                "source": best.get("来源"),
                "source_type": best.get("来源类型"),
                "owner": best.get("主责部门"),
                "version": best.get("版本"),
                "reviewer": best.get("审核者"),
                "updated_at": best.get("更新时间"),
                "community_source": bool(best.get("社区来源")),
                "matched_terms": matched_terms,
                "score": best_score,
                "features": self.extractor.extract(best.get("标准问法", ""), best, today),
            }
            return {"status": "matched", "answer": answer, "candidates": candidates}

        return {"status": "ambiguous", "answer": None, "candidates": candidates}

    def browse(
        self,
        category: str = "",
        query: str = "",
        limit: int = 30,
        today: date | None = None,
        overrides: dict[str, dict[str, Any]] | None = None,
        extensions: list[dict[str, Any]] | None = None,
        custom_entries: list[dict[str, Any]] | None = None,
        field_edits: dict[str, dict[str, Any]] | None = None,
        deleted_ids: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Browse active searchable knowledge entries by category or keyword."""
        today = today or date.today()
        entries = self.compose(overrides, extensions, custom_entries, field_edits, deleted_ids)
        results = []
        q_fold = query.strip().casefold()
        for entry in entries:
            if entry.get("状态") not in SEARCHABLE_STATUSES or self._is_expired(entry, today):
                continue
            if category and (entry.get("所属分类") or "未分类") != category:
                continue
            if q_fold:
                haystack = " ".join(
                    str(entry.get(field) or "")
                    for field in ("标准问法", "关联词条", "所属分类", "主责部门")
                ).casefold()
                if q_fold not in haystack:
                    continue
            results.append(
                {
                    "id": entry.get("问题ID"),
                    "question": entry.get("标准问法"),
                    "category": entry.get("所属分类") or "未分类",
                    "status": entry.get("状态"),
                    "owner": entry.get("主责部门") or "待确认",
                    "terms": split_aliases(entry.get("关联词条"))[:4],
                }
            )
            if len(results) >= limit:
                break
        return results

    def summary(
        self,
        today: date | None = None,
        overrides: dict[str, dict[str, Any]] | None = None,
        extensions: list[dict[str, Any]] | None = None,
        custom_entries: list[dict[str, Any]] | None = None,
        field_edits: dict[str, dict[str, Any]] | None = None,
        deleted_ids: set[str] | None = None,
    ) -> dict[str, Any]:
        today = today or date.today()
        entries = self.compose(overrides, extensions, custom_entries, field_edits, deleted_ids)
        active = [
            entry for entry in entries
            if entry.get("状态") in SEARCHABLE_STATUSES and not self._is_expired(entry, today)
        ]
        categories: dict[str, int] = {}
        for entry in active:
            category = entry.get("所属分类") or "未分类"
            categories[category] = categories.get(category, 0) + 1
        return {
            "total": len(entries),
            "searchable": len(active),
            "pending_review": sum(entry.get("状态") == "待审核" for entry in active),
            "published": sum(entry.get("状态") == "已发布" for entry in active),
            "excluded": len(entries) - len(active),
            "categories": categories,
        }

    def entry_detail(
        self,
        entry_id: str,
        overrides: dict[str, dict[str, Any]] | None = None,
        extensions: list[dict[str, Any]] | None = None,
        custom_entries: list[dict[str, Any]] | None = None,
        field_edits: dict[str, dict[str, Any]] | None = None,
        deleted_ids: set[str] | None = None,
    ) -> dict[str, Any] | None:
        for entry in self.compose(overrides, extensions, custom_entries, field_edits, deleted_ids):
            if entry.get("问题ID") == entry_id:
                return {
                    "entry": entry,
                    "features": self.extractor.extract(entry.get("标准问法", ""), entry),
                    "review": (overrides or {}).get(entry_id),
                }
        return None
