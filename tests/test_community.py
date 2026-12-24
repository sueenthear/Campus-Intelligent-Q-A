from fastapi.testclient import TestClient

from app import create_app
from service import CampusService


def build_client(tmp_path, review_key=""):
    service = CampusService(tmp_path / "community.db")
    return TestClient(create_app(service, review_key=review_key)), service


def test_unanswered_question_enters_community_pool(tmp_path):
    client, _ = build_client(tmp_path)

    first = client.post("/api/ask", json={"question": "火星天气怎么样"}).json()
    second = client.post("/api/ask", json={"question": "火星天气怎么样"}).json()

    assert first["status"] == "not_found"
    assert first["pool"]["id_label"] == "Q-0001"
    assert second["pool"]["joined_existing"] is True
    assert second["pool"]["ask_count"] == 2


def test_community_answer_becomes_searchable_only_after_review(tmp_path):
    client, _ = build_client(tmp_path)
    pool = client.post("/api/ask", json={"question": "火星天气怎么样"}).json()["pool"]

    response = client.post(
        f"/api/questions/{pool['id']}/answers",
        json={
            "author": "测试同学",
            "content": "这是用于验证审核链路的社区答案，内容长度足够。",
            "source": "",
            "source_type": "学生经验",
            "owner": "",
        },
    )
    assert response.status_code == 201
    answer = response.json()
    assert answer["status"] == "待审核"
    assert client.get("/api/search", params={"q": "火星天气怎么样"}).json()["status"] == "not_found"

    decision = client.post(
        f"/api/review/answers/{answer['id']}/decision",
        json={"decision": "approve", "reviewer": "测试审核员", "note": "链路验证"},
    )
    assert decision.status_code == 200
    assert decision.json()["entry_id"] == "CM-0001"

    result = client.get("/api/search", params={"q": "火星天气怎么样"}).json()
    assert result["status"] == "matched"
    assert result["answer"]["id"] == "CM-0001"
    assert result["answer"]["community_source"] is True


def test_official_answer_requires_a_source(tmp_path):
    client, _ = build_client(tmp_path)
    pool = client.post("/api/ask", json={"question": "测试来源校验"}).json()["pool"]

    response = client.post(
        f"/api/questions/{pool['id']}/answers",
        json={
            "author": "测试同学",
            "content": "这是一个没有填写来源的官方类答案内容。",
            "source": "",
            "source_type": "官网通知",
            "owner": "",
        },
    )

    assert response.status_code == 422


def test_rejected_answer_does_not_become_knowledge(tmp_path):
    client, _ = build_client(tmp_path)
    pool = client.post("/api/ask", json={"question": "测试退回流程"}).json()["pool"]
    answer = client.post(
        f"/api/questions/{pool['id']}/answers",
        json={
            "author": "测试同学",
            "content": "这是一个等待审核后被退回的社区答案。",
            "source": "",
            "source_type": "学生经验",
            "owner": "",
        },
    ).json()

    response = client.post(
        f"/api/review/answers/{answer['id']}/decision",
        json={"decision": "reject", "reviewer": "测试审核员", "note": "依据不足"},
    )

    assert response.status_code == 200
    assert response.json()["entry_id"] is None
    assert client.get("/api/search", params={"q": "测试退回流程"}).json()["status"] == "not_found"


def test_review_key_protects_decisions(tmp_path):
    client, _ = build_client(tmp_path, review_key="secret")
    pool = client.post("/api/ask", json={"question": "测试审核口令"}).json()["pool"]
    answer = client.post(
        f"/api/questions/{pool['id']}/answers",
        json={
            "author": "测试同学",
            "content": "这是一个需要审核口令才能处理的社区答案。",
            "source": "",
            "source_type": "学生经验",
            "owner": "",
        },
    ).json()

    denied = client.post(
        f"/api/review/answers/{answer['id']}/decision",
        json={"decision": "approve", "reviewer": "测试审核员", "note": ""},
    )
    allowed = client.post(
        f"/api/review/answers/{answer['id']}/decision",
        json={"decision": "approve", "reviewer": "测试审核员", "note": "", "review_key": "secret"},
    )

    assert denied.status_code == 403
    assert allowed.status_code == 200


def test_withdrawn_answer_is_removed_from_search(tmp_path):
    client, _ = build_client(tmp_path)
    pool = client.post("/api/ask", json={"question": "测试撤回已发布答案"}).json()["pool"]
    answer = client.post(
        f"/api/questions/{pool['id']}/answers",
        json={
            "author": "测试同学",
            "content": "这是一个先发布、随后需要撤回的社区答案。",
            "source": "",
            "source_type": "学生经验",
            "owner": "",
        },
    ).json()
    client.post(
        f"/api/review/answers/{answer['id']}/decision",
        json={"decision": "approve", "reviewer": "测试审核员", "note": "先发布"},
    )

    withdrawn = client.post(
        f"/api/review/answers/{answer['id']}/decision",
        json={"decision": "withdraw", "reviewer": "测试审核员", "note": "发现错误"},
    )

    assert withdrawn.status_code == 200
    assert withdrawn.json()["status"] == "已撤回"
    assert client.get("/api/search", params={"q": "测试撤回已发布答案"}).json()["status"] == "not_found"
    assert client.get(f"/api/questions/{pool['id']}").json()["status"] == "待回答"


def test_new_approved_answer_supersedes_the_previous_one(tmp_path):
    client, _ = build_client(tmp_path)
    pool = client.post("/api/ask", json={"question": "测试答案版本替换"}).json()["pool"]
    answers = []
    for content in ("这是第一版社区答案，内容足够长。", "这是第二版社区答案，内容足够长。"):
        answers.append(
            client.post(
                f"/api/questions/{pool['id']}/answers",
                json={
                    "author": "测试同学",
                    "content": content,
                    "source": "",
                    "source_type": "学生经验",
                    "owner": "",
                },
            ).json()
        )
    for answer in answers:
        client.post(
            f"/api/review/answers/{answer['id']}/decision",
            json={"decision": "approve", "reviewer": "测试审核员", "note": "版本验证"},
        )

    detail = client.get(f"/api/questions/{pool['id']}").json()
    statuses = {answer["id"]: answer["status"] for answer in detail["answers"]}
    result = client.get("/api/search", params={"q": "测试答案版本替换"}).json()

    assert statuses[answers[0]["id"]] == "已被替代"
    assert statuses[answers[1]["id"]] == "已通过"
    assert result["answer"]["text"] == "这是第二版社区答案，内容足够长。"


def test_community_knowledge_is_managed_from_the_answer_review(tmp_path):
    client, _ = build_client(tmp_path)
    pool = client.post("/api/ask", json={"question": "测试社区知识审核边界"}).json()["pool"]
    answer = client.post(
        f"/api/questions/{pool['id']}/answers",
        json={
            "author": "测试同学",
            "content": "这是一个用于验证社区知识审核边界的答案。",
            "source": "",
            "source_type": "学生经验",
            "owner": "",
        },
    ).json()
    approved = client.post(
        f"/api/review/answers/{answer['id']}/decision",
        json={"decision": "approve", "reviewer": "测试审核员", "note": "发布"},
    ).json()

    response = client.post(
        f"/api/review/knowledge/{approved['entry_id']}/decision",
        json={"decision": "expire", "reviewer": "测试审核员", "note": "不应从此入口处理"},
    )

    assert response.status_code == 409
