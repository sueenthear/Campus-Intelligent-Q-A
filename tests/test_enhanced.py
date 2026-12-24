from fastapi.testclient import TestClient

from app import create_app
from service import CampusService


def build_client(tmp_path, review_key=""):
    service = CampusService(tmp_path / "community.db")
    return TestClient(create_app(service, review_key=review_key)), service


def test_privacy_detection_and_redaction_in_community_pool(tmp_path):
    client, _ = build_client(tmp_path)

    response = client.post(
        "/api/ask",
        json={"question": "我的手机号13812345678无法接收火星基地验证码怎么办"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["privacy"]["has_sensitive"] is True
    assert payload["pool"] is not None
    assert "13812345678" not in payload["pool"]["question"]
    assert "138****5678" in payload["pool"]["question"]


def test_knowledge_feedback_updates_idempotently(tmp_path):
    client, _ = build_client(tmp_path)

    first = client.post(
        "/api/knowledge/KB-004/feedback",
        json={"voter_key": "voter-test-0001", "helpful": True},
    )
    assert first.status_code == 200
    assert first.json()["helpful"] == 1
    assert first.json()["unhelpful"] == 0

    changed = client.post(
        "/api/knowledge/KB-004/feedback",
        json={"voter_key": "voter-test-0001", "helpful": False, "reason": "入口有变动"},
    )
    assert changed.status_code == 200
    assert changed.json()["helpful"] == 0
    assert changed.json()["unhelpful"] == 1

    detail = client.get("/api/review/knowledge/KB-004").json()
    assert detail["feedback"] == {"helpful": 0, "unhelpful": 1}


def test_browse_by_category_and_keyword(tmp_path):
    client, _ = build_client(tmp_path)

    items = client.get("/api/browse", params={"category": "缴费校园卡", "limit": 10}).json()
    assert len(items) > 0
    assert all(item["category"] == "缴费校园卡" for item in items)


def test_handoff_lifecycle_and_access_isolation(tmp_path):
    client, _ = build_client(tmp_path, review_key="ops-key")

    created = client.post(
        "/api/handoffs",
        json={
            "question": "我需要人工核实跨学院选课学分认定",
            "requester": "张同学",
            "contact": "学号尾号 4021",
            "context": "已在教务系统提交申请但状态未更新",
        },
    )
    assert created.status_code == 201
    ticket = created.json()
    ticket_id = ticket["id"]
    token = ticket["access_token"]
    assert ticket["status"] == "待人工"
    assert ticket["id_label"] == "T-0001"

    # Unauthorized viewer cannot inspect someone else's ticket (AC-04)
    denied = client.get(f"/api/handoffs/{ticket_id}", params={"token": "wrong-token"})
    assert denied.status_code == 403

    # Authorized viewer can inspect
    viewed = client.get(f"/api/handoffs/{ticket_id}", params={"token": token})
    assert viewed.status_code == 200
    assert len(viewed.json()["messages"]) == 1

    # Staff action requires review_key
    no_key = client.post(
        f"/api/review/handoffs/{ticket_id}/action",
        json={"action": "claim", "operator": "教务值班老师"},
    )
    assert no_key.status_code == 403

    # Claim -> Request Info -> Student Supplement -> Reply -> User Close
    claimed = client.post(
        f"/api/review/handoffs/{ticket_id}/action",
        json={"action": "claim", "operator": "教务值班老师", "review_key": "ops-key"},
    )
    assert claimed.status_code == 200
    assert claimed.json()["status"] == "人工处理中"

    asked_info = client.post(
        f"/api/review/handoffs/{ticket_id}/action",
        json={
            "action": "request_info",
            "operator": "教务值班老师",
            "content": "请补充一下具体课程名称和开课学院。",
            "review_key": "ops-key",
        },
    )
    assert asked_info.status_code == 200
    assert asked_info.json()["status"] == "人工处理中"

    supplement = client.post(
        f"/api/handoffs/{ticket_id}/messages",
        json={"access_token": token, "sender": "张同学", "content": "课程是《数据结构》，信息学院开课。"},
    )
    assert supplement.status_code == 200
    assert len(supplement.json()["messages"]) == 4

    replied = client.post(
        f"/api/review/handoffs/{ticket_id}/action",
        json={
            "action": "reply",
            "operator": "教务值班老师",
            "content": "已核实，请于本周五前在教务系统提交跨院学分替代单。",
            "basis": "《宁波大学本科生课程替代管理办法》第4条",
            "review_key": "ops-key",
        },
    )
    assert replied.status_code == 200
    assert replied.json()["status"] == "已答复"
    assert replied.json()["basis"] == "《宁波大学本科生课程替代管理办法》第4条"

    closed = client.post(
        f"/api/handoffs/{ticket_id}/close",
        json={"access_token": token, "note": "已解决，谢谢老师"},
    )
    assert closed.status_code == 200
    assert closed.json()["status"] == "已关闭"


def test_review_overview_exposes_review_key_required_and_security_headers(tmp_path):
    client, _ = build_client(tmp_path, review_key="secret-123")

    response = client.get("/api/review/overview")
    assert response.status_code == 200
    assert response.json()["review_key_required"] is True
    assert "X-Request-ID" in response.headers
    assert "X-Response-Time" in response.headers
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_student_and_admin_page_routers_are_separated(tmp_path):
    client, _ = build_client(tmp_path)

    student_home = client.get("/")
    student_pending = client.get("/pending")
    admin_portal = client.get("/admin")
    legacy_review = client.get("/review")

    assert student_home.status_code == 200
    assert student_pending.status_code == 200
    assert admin_portal.status_code == 200
    assert legacy_review.status_code == 200
    assert "教师管理后台" in admin_portal.text
    assert "教师管理后台" not in student_home.text


def test_admin_knowledge_crud_full_lifecycle(tmp_path):
    client, _ = build_client(tmp_path, review_key="admin-key")

    # Create requires review_key
    denied = client.post(
        "/api/review/knowledge",
        json={
            "question": "校园摆渡车发车时间表在哪看？",
            "answer": "可在宁大微校园小程序“校园交通”栏目查看实时摆渡车时刻表。",
            "category": "宿舍生活",
            "source": "后勤管理处2026年交通通告",
            "source_type": "官网通知",
            "owner": "后勤管理处",
            "status": "已发布",
            "operator": "李老师",
        },
    )
    assert denied.status_code == 403

    # Create succeeds and becomes immediately searchable
    created = client.post(
        "/api/review/knowledge",
        json={
            "question": "校园摆渡车发车时间表在哪看？",
            "answer": "可在宁大微校园小程序“校园交通”栏目查看实时摆渡车时刻表。",
            "category": "宿舍生活",
            "terms": "摆渡车、校车、时刻表",
            "source": "后勤管理处2026年交通通告",
            "source_type": "官网通知",
            "owner": "后勤管理处",
            "status": "已发布",
            "operator": "李老师",
            "review_key": "admin-key",
        },
    )
    assert created.status_code == 201
    entry_id = created.json()["entry"]["问题ID"]
    assert entry_id == "ADM-0001"

    found = client.get("/api/search", params={"q": "校园摆渡车发车时间表在哪看？"}).json()
    assert found["status"] == "matched"
    assert found["answer"]["id"] == entry_id

    # Update modifies content and bumps version
    updated = client.put(
        f"/api/review/knowledge/{entry_id}",
        json={
            "question": "校园摆渡车发车时间表在哪看？",
            "answer": "已更新：请在“宁波大学”企业微信交通助手查看最新摆渡车发车班次。",
            "category": "宿舍生活",
            "terms": "摆渡车、校车、时刻表",
            "source": "后勤管理处2026年冬季通告",
            "source_type": "官网通知",
            "owner": "后勤管理处",
            "status": "已发布",
            "operator": "李老师",
            "note": "更新查看入口",
            "review_key": "admin-key",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["entry"]["版本"] == "v2.0"

    found_updated = client.get("/api/search", params={"q": "校园摆渡车发车时间表在哪看？"}).json()
    assert "企业微信交通助手" in found_updated["answer"]["text"]

    # Delete removes from search and detail
    deleted = client.request(
        "DELETE",
        f"/api/review/knowledge/{entry_id}",
        json={"operator": "李老师", "note": "线路暂停", "review_key": "admin-key"},
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert client.get(f"/api/review/knowledge/{entry_id}").status_code == 404
    assert client.get("/api/search", params={"q": "校园摆渡车发车时间表在哪看？"}).json()["status"] == "not_found"


def test_admin_can_edit_and_delete_builtin_json_entry(tmp_path):
    client, _ = build_client(tmp_path)

    updated = client.put(
        "/api/review/knowledge/KB-004",
        json={
            "question": "校园一卡通怎么充值？",
            "answer": "新版说明：支持支付宝校园卡与企业微信一卡通服务实时充值。",
            "category": "缴费校园卡",
            "terms": "一卡通、充值",
            "source": "计财处最新充值指南",
            "source_type": "官网通知",
            "owner": "计财处",
            "status": "已发布",
            "operator": "王老师",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["entry"]["状态"] == "已发布"

    found = client.get("/api/search", params={"q": "校园一卡通怎么充值？"}).json()
    assert found["status"] == "matched"
    assert "新版说明" in found["answer"]["text"]

    deleted = client.request(
        "DELETE",
        "/api/review/knowledge/KB-004",
        json={"operator": "王老师", "note": "下线旧条"},
    )
    assert deleted.status_code == 200
    assert client.get("/api/review/knowledge/KB-004").status_code == 404


def test_teacher_can_view_student_qa_history_and_privacy_is_masked(tmp_path):
    client, _ = build_client(tmp_path)

    client.post("/api/ask", json={"question": "校园一卡通怎么充值？", "session_id": "sess-alpha01"})
    client.post(
        "/api/ask",
        json={"question": "我的手机号13987654321收不到火星食堂验证码", "session_id": "sess-alpha01"},
    )

    history = client.get("/api/review/qa-history").json()
    assert history["summary"]["total"] == 2
    assert history["summary"]["matched"] == 1
    assert history["summary"]["not_found"] == 1
    assert history["summary"]["sensitive_count"] == 1

    # Latest record is the redacted sensitive question
    latest = history["items"][0]
    assert latest["status"] == "not_found"
    assert latest["has_sensitive"] is True
    assert "13987654321" not in latest["question"]
    assert "139****4321" in latest["question"]
    assert latest["session_id"] == "sess-alpha01"

    # Filtering by status works
    matched_only = client.get("/api/review/qa-history", params={"status": "matched"}).json()
    assert len(matched_only["items"]) == 1
    assert matched_only["items"][0]["matched_entry_id"] == "KB-004"


