from datetime import date

from app import create_app
from qa_engine import CampusSearch, FeatureExtractor
from service import CampusService


def test_exact_question_returns_grounded_answer():
    searcher = CampusSearch()
    result = searcher.search("校园一卡通怎么充值？", today=date(2026, 12, 24))

    assert result["status"] == "matched"
    assert result["answer"]["id"] == "KB-004"
    assert result["answer"]["status"] == "待审核"
    assert result["answer"]["source"]


def test_dictionary_alias_can_find_known_answer():
    searcher = CampusSearch()
    result = searcher.search("四六级成绩证明", today=date(2026, 12, 24))

    assert result["status"] == "matched"
    assert result["answer"]["id"] == "KB-025"


def test_expired_entries_are_not_returned():
    searcher = CampusSearch()
    result = searcher.search("体测时间", today=date(2027, 1, 2))

    assert all(candidate["id"] not in {"KB-026", "KB-029"} for candidate in result["candidates"])


def test_expiry_date_overrides_pending_status():
    searcher = CampusSearch()
    result = searcher.search("奖学金怎么申报", today=date(2026, 12, 24))

    assert all(candidate["id"] != "KB-043" for candidate in result["candidates"])


def test_unrelated_query_does_not_invent_an_answer():
    searcher = CampusSearch()
    result = searcher.search("火星天气怎么样", today=date(2026, 12, 24))

    assert result["status"] == "not_found"
    assert result["answer"] is None


def test_question_is_split_into_reviewable_features():
    searcher = CampusSearch()
    features = searcher.extractor.extract("一卡通丢了怎么挂失？")

    assert any(entity["name"] == "一卡通" for entity in features["entities"])
    assert features["intents"][0]["label"] == "故障处理"
    assert features["category"]["label"] == "缴费校园卡"
    assert any(risk["label"] == "门禁与权限" for risk in features["risks"])
    assert "答案" in features["quality"]["missing_fields"]


def test_past_expiry_date_is_a_high_risk_feature():
    searcher = CampusSearch()
    entry = next(item for item in searcher.entries if item["问题ID"] == "KB-043")

    features = searcher.extractor.extract(entry["标准问法"], entry, date(2026, 12, 24))

    assert any(risk["label"] == "已过失效日期" for risk in features["risks"])
    assert features["quality"]["priority"] == "high"
