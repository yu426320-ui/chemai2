import json

import pytest

from app import agent, agent_tools
from evaluation.score import quality
from test_agent_tools import account, toolkit
from test_exams import api, distribute, submission

pytestmark = pytest.mark.anyio


async def test_history_blocks_delete(api, db):
    for _ in range(3):
        await api("/practice/answer", {"question_id": 1, "answer": "A"}, who="student01")
    assert (await api("/questions/1/usage"))["has_history"]
    await api("/questions/1", method="DELETE", status=409)
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT target_difficulty FROM practice_records ORDER BY id").scalars().all() == [2, 2, 3]


async def test_unsupported_score(api, db, monkeypatch):
    from langchain_core.language_models.fake_chat_models import FakeListChatModel

    async def hallucinate(*args):
        yield "你上次考了88分。"
    monkeypatch.setattr(agent, "answer", hallucinate)
    for question in ("你好", "我上次考了多少分"):
        parts = [p async for p in agent.run(FakeListChatModel(responses=[""]), question, account(db))]
        assert "88" not in str(parts)
    assert "88" not in str(await api("/chat/history", who="student01"))


def test_extra_point():
    assert quality("知识点：电化学。也建议复习虚构甲这个知识点。", {"points": ["电化学"]}, {"电化学"}, {})


async def test_report_and_tools(api, db):
    path = await distribute(api)
    await api(path + "/start", {}, who="student01")
    await api(path + "/submit", submission("A", "错", "AB"), who="student01")
    report = await api("/reports/class?class_id=1&paper_id=1")
    row = next(r for r in report["submissions"] if r["status"] == "graded")
    assert row["score"] == 66.7 and path == f"/attempts/{row['attempt_id']}"
    tools = toolkit(db)
    assert tools["profile"].invoke({})["mastery"] == (await api("/reports/student", who="student01"))["mastery"]
    result = tools["exam_result"].invoke({"offset": 1, "count": 1})
    assert result["questions"][0]["id"] == 1 and result["remaining"] == 1
    assert json.loads(agent_tools.bounded(["长" * 500], 100))["remaining"] == 1


async def test_scope_and_pages(api):
    for n in range(21):
        await api("/papers", {"name": str(n)}, status=201)
    assert len((await api("/papers?page=1"))["items"]) == 20
    assert (await api("/papers?page=2"))["items"][0]["name"] == "0"
    assert (await api("/papers?page=1", who="other"))["total"] == 0
    await api("/practice/questions/2", who="student01", status=404)
    item = await api("/practice/questions/1", who="student01")
    assert "answer" not in item and "analysis" not in item
    await api("/questions/2", {"knowledge_point_ids": [1], "primary_point_id": 2}, method="PATCH", status=422)
    updated = await api("/questions/2", {"knowledge_point_ids": [1, 2], "primary_point_id": 2}, method="PATCH")
    assert updated["primary_point_id"] == 2


async def test_target_at_selection(api, db):
    first = await api("/practice/next", who="student01")
    body = {"question_id": first["question"]["id"], "answer": "A"}
    await api("/practice/answer", dict(body, answer="B"), who="student01")
    await api("/practice/answer", dict(body, progress_id=first["progress_id"]), who="student01")
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT target_difficulty FROM practice_records ORDER BY id").scalars().all() == [2, 2]


async def test_report_handover(api, db):
    path = await distribute(api)
    await api(path + "/start", {}, who="student01")
    await api(path + "/submit", submission("A"), who="student01")
    assert (await api("/papers/1/classes"))[0]["id"] == 1
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE classes SET teacher_id=(SELECT id FROM users WHERE username='other')")
    assert await api("/papers/1/classes") == []
    report = await api("/reports/class?class_id=1&paper_id=1", who="other")
    assert all(row["attempt_id"] is None and row["score"] is None for row in report["submissions"])
    await api(path + "/result", who="other", status=403)


async def test_read_timeout_and_offline_prompts(api, db, monkeypatch):
    from langchain_core.language_models.fake_chat_models import FakeListChatModel

    async def answer(message):
        model = FakeListChatModel(responses=[""])
        return "".join([p async for p in agent.run(model, message, account(db)) if isinstance(p, str)])

    monkeypatch.setattr(agent, "TOOL_TIMEOUT", 0)
    assert "查询超时" in await answer("查弱项")
    assert "AI 化学助教" in await answer("你是不是AI")
    assert "一步" in await answer("我不想学了")
    assert "继续" in await answer("水是什么？什么是配平？如何判断？")
