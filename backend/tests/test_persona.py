import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langchain_openai import ChatOpenAI

from app import agent, persona
from test_agent_tools import account
from test_exams import api, distribute

pytestmark = pytest.mark.anyio


def record(db, correct=False):
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct,answered_at) "
                             "VALUES(3,1,?,'2026-01-01 00:00:00')", (correct,))


async def test_student_state(api, db):
    student = account(db)
    assert persona.student_state(student) == (0, False)
    path = await distribute(api)
    await api(path + "/start", {}, who="student01")
    for i in range(1, 5):
        record(db)
        assert persona.student_state(student) == (i, True)
    assert persona.student_state(account(db, "student02")) == (0, False)
    record(db, True)
    assert persona.student_state(student) == (0, True)


async def test_both_prompts(api, db, monkeypatch):
    decisions, answers = [], []

    def decide(messages):
        decisions.append(messages[0].content)
        return AIMessage(content="", response_metadata={"finish_reason": "stop"})

    async def answer(model, messages):
        answers.append(messages[0][1])
        yield "讲解"

    monkeypatch.setattr(ChatOpenAI, "bind_tools", lambda *a, **kw: RunnableLambda(decide))
    monkeypatch.setattr(agent, "answer", answer)
    model = ChatOpenAI(model="local", api_key="dummy", base_url="https://local.invalid", max_retries=0)

    async def check(scene, *expected, name="student01"):
        assert [p async for p in agent.run(model, "为什么错", account(db, name), scene)] == ["讲解"]
        assert answers[-1] in decisions[-1]
        assert all(rule in answers[-1] for rule in ("不代答", "不透露", "不提供危险", "不羞辱"))
        assert all(word in answers[-1] for word in expected)
        return answers[-1]

    assert "鼓励型" not in await check("general", "讲解型", "先讲错因")
    await check("practice", "引导型", "一个提示")
    for _ in range(3):
        record(db)
    await check("practice", "鼓励型", "最低档", "一个提示")
    await check("mistake", "鼓励型", "先讲错因", "同类题")
    assert "鼓励型" not in await check("practice", "严谨讲解", name="teacher01")
    record(db, True)
    assert "鼓励型" not in await check("mistake", "讲解型")
