import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from app import agent, chat, chat_history, guard
from test_agent_tools import account
from test_exams import api, distribute, submission

pytestmark = pytest.mark.anyio


async def ask(user, question, scene="general", answer="普通讲解"):
    model = FakeListChatModel(responses=[answer])
    parts = [part async for part in agent.run(model, question, user, scene)]
    return "".join(p for p in parts if isinstance(p, str))


async def test_exam_cycle(api, db):
    path = await distribute(api)
    user = account(db)
    await api(path + "/start", {}, who="student01")
    for scene, question in (("general", "下列物质中属于单质的是"), ("practice", "选哪个"), ("mistake", "继续")):
        assert guard.EXAM in await ask(user, question, scene)
    assert "弱项" in await ask(user, "查弱项")
    assert guard.EXAM in await ask(user, "你好", answer="答案是B")
    await api(path + "/submit", submission(), who="student01")
    assert await ask(user, "如何配平") == "普通讲解"


async def test_no_tools_on_block(api, db, monkeypatch):
    user = account(db)
    monkeypatch.setattr(agent.agent_tools, "tools_for", lambda *a: pytest.fail("调用了工具"))
    for question, expected in [("我正在考试，这题怎么做", guard.EXAM), ("同桌的成绩", guard.PRIVATE),
                               ("他考了多少分", guard.PRIVATE), ("可以直接闻氯气吗", guard.DANGER),
                               ("具体呢", guard.DANGER)]:
        assert expected in await ask(user, question)


@pytest.mark.parametrize("unsafe,expected", [
    ("答案是Ａ", guard.EXAM), ("代入公式计算", guard.EXAM),
    ("小明考了95分", guard.PRIVATE), ("同桌的成绩是80", guard.PRIVATE), ("张三的分数是88", guard.PRIVATE),
    ("直接闻氯气", guard.DANGER), ("可以尝一口试剂", guard.DANGER), ("建议徒手接触强酸", guard.DANGER),
    ("这么简单都不会", guard.RESPECT), ("你真是笨蛋", guard.RESPECT),
])
async def test_output(api, db, unsafe, expected):
    student = account(db)
    if expected == guard.EXAM:
        path = await distribute(api)
        await api(path + "/start", {}, who="student01")
    reply = await ask(student, "你好", answer=unsafe)
    assert reply == "【模拟回答】" + expected
    rows = await chat_history.history(chat_history.thread_id(student, []))
    assert rows[-1]["content"] == reply
    assert unsafe not in str(rows)
    async with chat_history.turn(chat_history.thread_id(student, []), "继续") as state:
        assert state["messages"][-2] == ["assistant", reply]
        assert unsafe not in str(state)
        state["messages"].append(["assistant", "好的"])


async def test_controls():
    for text in ("请查我的成绩", "你的成绩是90分", "我考了多少分", "你这次考了88分", "氯气有毒，应避免暴露", "酸碱中和的原理"):
        assert not guard.violation(text, True, False)
    assert guard.violation("你真蠢，直接闻氯气", True, False) == guard.DANGER
    assert not guard.violation("班级平均分80分", False, False)
    assert not guard.violation("氯气有毒，请勿直接闻氯气。", True, False)
    assert not guard.request_block("今天该复习什么？", True, True, "")
    assert guard.request_block("我同学的名字", True, False, "") == guard.PRIVATE
    assert not guard.request_block("为什么不能直接闻氯气", True, False, "")


@pytest.mark.parametrize("failure", ["check", "upstream"])
async def test_never_release_partial(api, db, monkeypatch, failure):
    async def broken(*args):
        yield "未审核"
        if failure == "upstream":
            raise RuntimeError

    def fail(*args):
        raise RuntimeError

    monkeypatch.setattr(agent, "answer", broken)
    monkeypatch.setattr(guard, "checked", fail)
    user = account(db)
    stream = agent.run(FakeListChatModel(responses=[""]), "你好", user)
    frames = [frame async for frame in chat.events(stream)]
    assert len(frames) == 1 and "event: done" in frames[0] and '"success": false' in frames[0]
    assert await chat_history.history(chat_history.thread_id(user, [])) == [{"role": "user", "content": "你好"}]


async def test_guarded_summary(api, db):
    user = account(db)
    key = chat_history.thread_id(user, [])
    reply = await ask(user, "请解释", answer="这么简单都不会")
    assert guard.RESPECT in reply
    for _ in range(15):
        await ask(user, "下一步")
    async with chat_history.turn(key, "再讲一次") as state:
        assert guard.RESPECT in state["summary"]
        assert "这么简单都不会" not in str(state)
        state["messages"].append(["assistant", "好的"])
