import asyncio
import json
import socket

import httpx
import pytest
from fastapi import HTTPException
from langchain_core.language_models.fake_chat_models import FakeListChatModel, FakeListChatModelError
from langchain_core.messages import AIMessageChunk

from app import chat_model as models
from app.chat import events

pytestmark = pytest.mark.anyio


async def test_offline(monkeypatch):
    def deny(*args):
        pytest.fail("不应联网")

    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    first = [part async for part in models.answer(models.chat_model(), "配平")]
    assert len(first) > 1 and "模拟" in "".join(first)
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "0")
    monkeypatch.setenv("OPENAI_MODEL", "")
    with pytest.raises(HTTPException) as error:
        models.chat_model()
    assert error.value.status_code == 503
    monkeypatch.setenv("OPENAI_API_KEY", "")
    assert first == [part async for part in models.answer(models.chat_model(), "配平")]


async def test_configured_model(monkeypatch):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "0")
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    monkeypatch.setenv("OPENAI_MODEL", "local")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://localhost/v1")
    seen = []

    class StandIn(FakeListChatModel):
        async def _astream(self, messages, **kwargs):
            seen.append([(m.type, m.content) for m in messages])
            assert "tools" not in kwargs
            async for chunk in super()._astream(messages, **kwargs):
                yield chunk

    def build(**kwargs):
        assert kwargs == dict(model="local", api_key="dummy", base_url="http://localhost/v1", streaming=True, max_retries=0)
        return StandIn(responses=["ok"])

    monkeypatch.setattr(models, "ChatOpenAI", build)
    for question in ["第一问", "第二问"]:
        assert "".join([p async for p in models.answer(models.chat_model(), [("system", models.PROMPT), ("user", question)])]) == "ok"
        assert seen[-1] == [("system", models.PROMPT), ("human", question)]
    with pytest.raises(FakeListChatModelError):
        [p async for p in models.answer(StandIn(responses=["x"], error_on_chunk_number=0), "失败")]


@pytest.mark.parametrize("reason", [None, "length", "content_filter", "stop"])
async def test_upstream_finish(reason):
    def respond(request):
        packet = {"id": "chatcmpl-test", "object": "chat.completion.chunk", "created": 1, "model": "local",
                  "choices": [{"index": 0, "delta": {"content": "首段"}, "finish_reason": None}]}
        body = f"data: {json.dumps(packet)}\n\n"
        if reason:
            packet["choices"] = [{"index": 0, "delta": {}, "finish_reason": reason}]
            body += f"data: {json.dumps(packet)}\n\ndata: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        model = models.ChatOpenAI(model="local", api_key="dummy", base_url="https://local.invalid/v1",
                                  http_async_client=client, streaming=True, max_retries=0)
        frames = [frame async for frame in events(models.answer(model, "问题"))]
    assert len(frames) == 2 and "首段" in frames[0]
    assert frames[-1].startswith("event: done")
    result = json.loads(frames[-1].split("data: ")[1])
    assert result["success"] is (reason == "stop")
    if reason != "stop":
        assert result["data"] is None and result["error"]


async def test_filter():
    class Model:
        async def astream(self, messages):
            yield AIMessageChunk(content="参数", tool_call_chunks=[{"args": "{}"}])
            yield AIMessageChunk(content="正文", response_metadata={"finish_reason": "stop"})

    assert [p async for p in models.answer(Model(), "问题")] == ["正文"]


async def test_chat_api(client, monkeypatch):
    from app.main import seed_demo

    seed_demo()
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    body = {"message": "配平"}

    async def check(status, payload=body, headers=None):
        response = await client.post("/api/chat", json=payload, headers=headers)
        assert response.status_code == status
        if status != 200:
            result = response.json()
            assert result == {"success": False, "data": None, "error": result["error"]}
            assert result["error"]
            return
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-cache"
        assert response.headers["x-accel-buffering"] == "no"
        assert response.text.count("event: text") > 1
        assert response.text.count("event: done") == 1

    await check(401)
    for name in ("admin01", "teacher01", "student01"):
        login = await client.post("/api/auth/login", json={"username": name, "password": "test-only"})
        headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
        await check(403 if name == "admin01" else 200, headers=headers)
    for scene in ("practice", "mistake", "general"):
        await check(200, {**body, "scene": scene}, headers)
    for invalid in ({}, {"message": "   "}, {**body, "history": []}, {**body, "scene": None},
                    {**body, "scene": "teacher"}, {**body, "streak": 3}):
        await check(422, invalid, headers)
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "0")
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    monkeypatch.setenv("OPENAI_MODEL", "")
    await check(503, headers=headers)


async def test_frames(monkeypatch):
    from app import chat

    async def generate(mode):
        if mode != "empty":
            yield "一"
            yield "二"
        if mode == "fail":
            raise RuntimeError("secret")

    wait = asyncio.wait
    timeouts = [15, 15]

    async def clock(tasks, timeout):
        if timeouts:
            assert timeout == timeouts.pop()
            return set(), tasks
        return await wait(tasks, timeout=timeout)

    monkeypatch.setattr(asyncio, "wait", clock)
    frames = [frame async for frame in chat.events(generate("ok"))]
    assert frames[:2] == [": heartbeat\n\n"] * 2
    assert len(frames) == 5 and "一" in frames[2] and "二" in frames[3]
    assert frames[-1] == chat.event("done", chat.success({}))
    for mode in ("empty", "fail"):
        frames = [frame async for frame in chat.events(generate(mode))]
        assert frames[-1].startswith("event: done") and '"success": false' in frames[-1]
        assert "secret" not in frames[-1]


async def test_archive(db, tmp_path, monkeypatch):
    from app.chat_history import connect, history, turn

    monkeypatch.chdir(tmp_path)
    async with connect() as conn:
        assert await conn.execute_fetchall("PRAGMA busy_timeout") == [(250,)]
    async with turn("student:1", "问") as state:
        state["messages"].append(["assistant", "答"])
    with pytest.raises(RuntimeError):
        async with turn("student:1", "追问") as state:
            assert state["messages"][1] == ["assistant", "答"]
            raise RuntimeError
    assert [m["content"] for m in await history("student:1")] == ["问", "答", "追问"]
    assert await history("student:2") == []
