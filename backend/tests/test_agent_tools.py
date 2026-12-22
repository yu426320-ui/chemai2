import asyncio
from datetime import timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app import database as db, reviews
from app.agent_tools import bounded, tools_for
from test_exams import api, distribute, submission

pytestmark = pytest.mark.anyio


def account(engine, name="student01"):
    with engine.connect() as conn:
        return conn.execute(select(db.users).where(db.users.c.username == name)).one()


def toolkit(engine, name="student01", message=""):
    return {t.name: t for t in tools_for(account(engine, name), message)}


async def test_search(api, db):
    student, teacher = toolkit(db), toolkit(db, "teacher01")
    assert len(student) == 9 and len(teacher) == 5
    assert set(teacher) == {"find_point", "knowledge_map", "search_questions", "exam_result", "class_summary"}
    assert "class_summary" not in student and not toolkit(db, "admin01")
    assert all("student_id" not in t.args for t in student.values())
    with db.begin() as conn:
        conn.exec_driver_sql("""UPDATE knowledge_points SET aliases='["氧还"]' WHERE id=1""")
        conn.exec_driver_sql("UPDATE knowledge_points SET parent_id=1 WHERE id=2")
    assert student["find_point"].invoke({"name": "氧还"})["id"] == 1
    assert not student["find_point"].invoke({"name": "酸碱"})
    assert teacher["knowledge_map"].invoke({"point_id": 1})["children"] == ["氧化还原反应"]
    search = student["search_questions"]
    assert not search.invoke({"difficulty": 1})
    assert [q["id"] for q in search.invoke({"point_id": 1})] == [1]
    with db.begin() as conn:
        for i in range(20):
            conn.exec_driver_sql("""INSERT INTO questions(content,type,options,answer,analysis,difficulty,review_status,created_by,created_at)
                VALUES('题','blank','[]','秘密','解析',1,'approved',1,CURRENT_TIMESTAMP)""")
    assert len(search.invoke({})) == 5
    assert len(search.invoke({"count": 20})) == 20
    assert all(set(q) == {"id", "content", "type", "difficulty"} for q in search.invoke({}))
    with pytest.raises(ValidationError):
        search.invoke({"count": 21})


async def test_results(api, db):
    path = await distribute(api)
    student, other, teacher = toolkit(db), toolkit(db, "student02"), toolkit(db, "teacher01")
    await api(path + "/start", {}, who="student01")
    assert not student["exam_result"].invoke({})
    assert "进行中" in student["explain_mistake"].invoke({"question_id": 1})
    await api(path + "/submit", submission("B", "错", "AB"), who="student01")
    args = {"attempt_id": int(path.split("/")[-1])}
    result = student["exam_result"].invoke(args)
    assert result == teacher["exam_result"].invoke(args)
    assert len(result["questions"]) == 3 and all(set(q) == {"id", "is_correct"} for q in result["questions"])
    assert not other["exam_result"].invoke(args)
    assert not toolkit(db, "other")["exam_result"].invoke(args)
    assert not other["explain_mistake"].invoke({"question_id": 1})
    mistake = student["explain_mistake"].invoke({"question_id": 1})
    assert (mistake["answer"], mistake["correct_answer"], mistake["similar_id"]) == ("B", "A", 2)
    profile = student["profile"].invoke({})
    assert profile["recent_scores"] == [result["score"]] and profile["weak_points"][0]["error_rate"] == 1
    report = teacher["class_summary"].invoke({})[0]
    assert report["student_total"] == 2 and report["points"][0]["error_rate"] == 1
    chosen = student["assign_practice"].invoke({})
    assert {row["id"] for row in chosen} == {1, 2} and len(chosen) == 2
    with db.connect() as conn:
        assert not conn.exec_driver_sql("SELECT * FROM practice_records").all()


async def test_class_scope(api, db):
    summary = toolkit(db, "teacher01")["class_summary"]
    assert "class_id" not in summary.args
    with pytest.raises(ValidationError):
        summary.invoke({"class_id": 1})
    other = account(db, "other")
    assert toolkit(db, "other")["class_summary"].invoke({}) == []
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO classes(name,teacher_id) VALUES(?,?)", [
            ("第二班", 1), ("外班", other.id)])
    reports = summary.invoke({})
    assert len(reports) == 2
    assert reports[1] == {"name": "第二班", "student_total": 0, "points": []}


async def test_unanswered_mistake(api, db):
    path = await distribute(api)
    await api(path + "/start", {}, who="student01")
    await api(path + "/submit", {"answers": [{"question_id": 2, "answer": "  "}]}, who="student01")
    explain = toolkit(db)["explain_mistake"]
    for qid in (1, 2):
        assert not explain.invoke({"question_id": qid})


async def test_quantity_is_not_question_id(api, db):
    await distribute(api)
    for message in ("请帮我把3道题加入复习", "把3题加入复习"):
        add = toolkit(db, message=message)["add_review"]
        assert "明确" in add.invoke({"question_id": 3})
    with db.connect() as conn:
        assert not conn.exec_driver_sql("SELECT id FROM review_tasks").all()
    add = toolkit(db, message="请帮我把第3道题加入复习")["add_review"]
    assert add.invoke({"question_id": 3})["question_id"] == 3


async def test_add(api, db):
    args = {"question_id": 1}
    assert "明确" in toolkit(db, message="不要把第1题加入复习")["add_review"].invoke(args)
    tools = toolkit(db, message="把第1题加入复习")
    add = tools["add_review"]
    a, b = await asyncio.gather(add.ainvoke(args), add.ainvoke(args))
    assert a == b and a["question_id"] == 1
    with db.begin() as conn:
        row = conn.exec_driver_sql("SELECT * FROM review_tasks").one()
        assert row.level == 0 and row.last_answer is None and row.last_correct is None
        conn.exec_driver_sql("UPDATE review_tasks SET level=2,due_at=?", ((reviews.now_utc().replace(tzinfo=None) - timedelta(days=1)).isoformat(" "),))
    add.invoke(args)
    assert tools["due_reviews"].invoke({})[0]["level"] == 2
    assert tools["profile"].invoke({})["due_review_count"] == 1
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE review_tasks SET level=5,due_at=NULL")
    assert "完成" in add.invoke(args)


def test_budget():
    data = {"x": "a" * (32768 - 8)}
    assert len(bounded(data, 32768).encode()) == 32768
    assert "省略" in bounded(["长" * 20000], 32768)


async def test_conversation(api, db, client, monkeypatch):
    from app.auth import issue_token

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    headers = {"Authorization": "Bearer " + issue_token(account(db), "access")}

    async def ask(text, who=None):
        import json
        response = await client.post("/api/chat", json={"message": text}, headers=who or headers)
        frames = [(s.splitlines()[0][7:], json.loads(s.split("data: ")[1])) for s in response.text.split("\n\n") if s]
        assert frames[-1] == ("done", {"success": True, "data": {}, "error": None}), frames
        names = [p["data"]["name"] for event, p in frames if event == "tool"]
        assert [event for event, _ in frames] == ["tool"] * len(names) + ["text"] * (len(frames)-1-len(names)) + ["done"]
        assert all(set(p["data"]) == {"name", "text"} for event, p in frames if event == "tool")
        return names

    await api("/chat/history", who=None, status=401)
    await api("/chat/history", who="admin01", status=403)
    await api("/chat/history?thread_id=1", who="student01", status=422)
    assert await api("/chat/history", who="student01") == []
    assert await ask("查弱项") == ["profile"]
    assert await ask("好") == ["assign_practice"]
    assert await ask("氧化还原搜题") == ["find_point", "search_questions"]
    assert await ask("把第1题加入复习") == ["add_review"]
    saved = await api("/chat/history", who="student01")
    assert [m["role"] for m in saved] == ["user", "assistant"] * 4
    assert saved[-2]["content"] == "把第1题加入复习"
    assert "复习时间" in saved[-1]["content"]
    assert await api("/chat/history", who="student02") == []
    assert await ask("班级概况", {"Authorization": "Bearer " + issue_token(account(db, "teacher01"), "access")}) == ["class_summary"]
    history = await api("/chat/history")
    assert len(history) == 2 and "2 名学生" in history[-1]["content"]
    with db.begin() as conn:
        assert conn.exec_driver_sql("SELECT student_id FROM review_tasks").all() == [(3,)]
        assert not conn.exec_driver_sql("SELECT id FROM practice_records").all()
        conn.exec_driver_sql("UPDATE classes SET teacher_id=5")
    assert await api("/chat/history") == []


async def test_compress():
    from app.agent import compress
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    model = FakeListChatModel(responses=["ok"])
    state = {"messages": [["user", str(i)] for i in range(30)], "summary": ""}
    await compress(state, model)
    assert not state["summary"] and len(state["messages"]) == 30
    for i in (30, 41):
        state["messages"].append(["user", str(i)])
        recent = state["messages"][-20:]
        await compress(state, model)
        assert state["messages"] == recent and "user: 0" in state["summary"]
        state["messages"].extend([["user", str(j)] for j in range(i+1, i+11)])


async def test_remote_protocol(api, db):
    import json
    import httpx
    from app.agent import run
    from app.chat_model import ChatOpenAI

    requests = []

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        delta = {"role": "assistant", "content": "最终回答" if "tools" not in body else "内部决策"}
        reason = "stop"
        if len(requests) == 1:
            reason = "tool_calls"
            delta["tool_calls"] = [
                {"index": i, "id": f"tool{i}", "type": "function",
                 "function": {"name": "search_questions", "arguments": json.dumps(args)}}
                for i, args in enumerate([{}, {}, {"student_id": 4}])]
        packet = {"id": "chatcmpl-test", "object": "chat.completion.chunk", "created": 1, "model": "local",
                  "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              text=f"data: {json.dumps(packet)}\n\ndata: [DONE]\n\n")

    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE questions SET content=?", ("长" * 7000,))
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        model = ChatOpenAI(model="local", api_key="dummy", base_url="https://local.invalid/v1",
                           http_async_client=client, streaming=True, max_retries=0)
        parts = [p async for p in run(model, "搜题", account(db))]
    assert [p["name"] for p in parts[:-1]] == ["search_questions"] * 2
    assert parts[-1] == "最终回答"
    assert len(requests) == 3 and "tools" not in requests[-1]
    results = [m["content"] for m in requests[-1]["messages"] if m["role"] == "tool"]
    assert len(results) == 3 and sum(len(r.encode()) for r in results) <= 32768
    assert any("省略" in r for r in results) and any("参数不合法" in r for r in results)


async def test_exhaustion(api, db, monkeypatch):
    from app import agent, chat
    from langchain_core.language_models.fake_chat_models import FakeListChatModel

    calls = []

    def repeat(*args):
        calls.append(1)
        return "profile", {}

    monkeypatch.setattr(agent, "fake_call", repeat)
    parts = agent.run(FakeListChatModel(responses=["no"]), "循环", account(db))
    frames = [f async for f in chat.events(parts)]
    assert 1 < len(calls) <= 8
    assert len([f for f in frames if f.startswith("event: done")]) == 1
    assert '"success": false' in frames[-1]


async def test_lock_and_recovery(api, db, monkeypatch):
    from app import chat_history, chat, agent
    from langchain_core.language_models.fake_chat_models import FakeListChatModel

    user = account(db)
    key = chat_history.thread_id(user, [])
    async def save():
        async with chat_history.turn(key, "问") as state:
            state["messages"].append(["assistant", "答"])

    with db.connect() as writer:
        original = writer.exec_driver_sql("PRAGMA busy_timeout").scalar()
        writer.exec_driver_sql("BEGIN IMMEDIATE")
        pending = asyncio.create_task(save())
        await asyncio.sleep(0.04)
        assert not pending.done()
        writer.rollback()
        await pending
        assert writer.exec_driver_sql("PRAGMA busy_timeout").scalar() == original

        async def locked(model, messages):
            writer.exec_driver_sql("BEGIN IMMEDIATE")
            yield "复习已添加"

        monkeypatch.setattr(agent, "answer", locked)
        stream = agent.run(FakeListChatModel(responses=[""]), "把第1题加入复习", user)
        frames = [f async for f in chat.events(stream)]
        assert '"success": false' in frames[-1]
        writer.rollback()
        assert writer.exec_driver_sql("SELECT count(*) FROM review_tasks").scalar() == 1
    await asyncio.gather(save(), save())
    rows = await chat_history.history(key)
    assert [r["content"] for r in rows] == ["问", "答", "把第1题加入复习", "问", "答", "问", "答"]


async def test_denied_and_followup(api, db):
    from app import agent
    from langchain_core.language_models.fake_chat_models import FakeListChatModel

    async def ask(text):
        model = FakeListChatModel(responses=["【模拟回答】"])
        parts = [p async for p in agent.run(model, text, account(db))]
        return "".join(p for p in parts if isinstance(p, str))

    assert "无权" in await ask("我们班的班级概况")
    assert "班级概况" in await ask("刚才问了什么")
    assert "明确" in await ask("不要把第1题加入复习")
    assert "明确" in await ask("请帮我把1道题加入复习")
    with db.connect() as conn:
        assert not conn.exec_driver_sql("SELECT id FROM review_tasks").all()
