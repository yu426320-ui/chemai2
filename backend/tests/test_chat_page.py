import asyncio
import json
import re
import socket

import httpx
import pytest
import uvicorn
from playwright.async_api import async_playwright, expect

from app import chat
from app.main import app
from test_question_page import assets, sign_in

pytestmark = pytest.mark.anyio


@pytest.fixture
async def server(db, monkeypatch):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        service = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        task = asyncio.create_task(service.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not service.started:
                    await asyncio.sleep(0.02)
            yield url
        finally:
            service.should_exit = True
            await task


@pytest.fixture
def paused_answer(monkeypatch):
    closed = asyncio.Event()

    async def paused(model, message):
        try:
            yield "首段"
            await asyncio.Event().wait()
        finally:
            closed.set()

    monkeypatch.setattr(chat.agent, "answer", paused)
    return closed


async def test_profile_replay(server, db):
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct) VALUES(3,1,0),(3,1,1)")
        conn.exec_driver_sql("INSERT INTO review_tasks(student_id,question_id,level,due_at) VALUES(3,1,0,datetime('now','+1 day'))")
    async with httpx.AsyncClient(base_url=server, trust_env=False) as client:
        login = await client.post("/api/auth/login", json={"username": "student01", "password": "test-only"})
        headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
        question = "请看我的学生画像，告诉我弱项、最近成绩和待复习数。"
        async with client.stream("POST", "/api/chat", headers=headers, json={"message": question}) as response:
            lines = response.aiter_lines()
            frames = []
            async for line in lines:
                if line.startswith("event: "):
                    payload = json.loads((await anext(lines)).removeprefix("data: "))
                    assert payload["success"] and payload["error"] is None
                    frames.append((line[7:], payload["data"]))
    assert frames[0] == ("tool", {"name": "profile", "text": "正在查你的学习情况"})
    assert frames[-1] == ("done", {})
    assert all(event == "text" and len(data["text"]) == 1 for event, data in frames[1:-1])
    answer = "".join(data["text"] for _, data in frames[1:-1])
    assert "模拟回答" in answer and "氧化还原" in answer and "今天待复习 0 道" in answer


async def test_early_text_and_disconnect(server, paused_answer):
    async with httpx.AsyncClient(base_url=server, trust_env=False) as client:
        login = await client.post("/api/auth/login", json={"username": "student01", "password": "test-only"})
        headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
        async with client.stream("POST", "/api/chat", headers=headers, json={"message": "问"}) as response:
            assert "首段" in await anext(response.aiter_text())
        await asyncio.wait_for(paused_answer.wait(), 3)


@pytest.fixture
async def page(server, assets):
    async def serve(route):
        url = route.request.url
        if url.startswith(server + "/api/"):
            await route.continue_()
        elif url.startswith(server + "/assets/"):
            await route.fulfill(path=assets / url[len(server) + 1:])
        else:
            await route.fulfill(path=assets / "index.html")

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel="msedge")
        page = await browser.new_page(base_url=server)
        page.set_default_timeout(8000)
        await page.route("**/*", serve)
        yield page
        await browser.close()


async def ask(page, text="如何配平"):
    await page.get_by_label("问题", exact=True).fill(text)
    await page.get_by_role("button", name=re.compile(r"发\s*送")).click()


@pytest.mark.parametrize("user", ["teacher01", "student01"])
async def test_fake_page(page, user):
    await page.goto("/student/chat")
    await sign_in(page, user)
    await expect(page.get_by_text("今天想弄懂", exact=False)).to_be_visible()
    await page.get_by_label("问题", exact=True).fill("   ")
    await expect(page.get_by_role("button", name=re.compile(r"发\s*送"))).to_be_disabled()
    await ask(page)
    answer = page.locator(".chat-answer")
    await expect(answer).to_contain_text("模拟回答")
    await expect(page.get_by_label("问题", exact=True)).to_be_disabled()
    await expect(answer).to_contain_text("化学计量数。")
    await expect(page.get_by_label("问题", exact=True)).to_be_enabled()
    await page.reload()
    await expect(answer).to_contain_text("化学计量数。")
    await ask(page, "查弱项" if user == "student01" else "班级概况")
    await expect(page.locator(".chat-tool")).to_have_text("正在查你的学习情况" if user == "student01" else "正在查班级概况")
    await page.get_by_role("button", name="对话历史").click()
    await expect(page.locator(".chat-tool")).to_have_count(0)
    await expect(page.locator(".chat-question")).to_have_count(2)


async def test_admin(page):
    await page.goto("/student/chat")
    await sign_in(page, "admin01")
    await expect(page.get_by_text("无权访问")).to_be_visible()
    await expect(page.get_by_role("link", name="对话")).to_have_count(0)


async def test_protocol_and_retry(page, monkeypatch):
    requests = []

    async def intercept(route):
        requests.append(route.request.post_data_json)
        if len(requests) == 1:
            await route.fulfill(status=401, json={"success": False, "data": None, "error": "未授权"})
        else:
            await route.continue_()

    async def frames(parts):
        data = chat.event("text", chat.success({"text": "中文"})).replace("\n", "\r\n").encode()
        split = data.index("中".encode()) + 1
        yield b": heartbeat\r\n\r\n" + data[:split]
        await asyncio.sleep(0.05)
        yield data[split:] + chat.event("text", chat.success({"text": "正文"})).encode()
        if len(requests) == 2:
            yield chat.event("done", {"success": False, "data": None, "error": "模拟失败"})
        elif len(requests) == 4:
            yield chat.event("done", chat.success({}))

    monkeypatch.setattr(chat, "events", frames)
    await page.route("**/api/chat", intercept)
    await page.goto("/student/chat")
    await sign_in(page)
    await ask(page)
    await expect(page.get_by_text("模拟失败")).to_be_visible()
    retry = page.get_by_role("button", name=re.compile(r"重\s*试"))
    await retry.click()
    await expect(page.get_by_text("回答中断，请重试")).to_be_visible()
    await retry.click()
    await expect(retry).to_have_count(0)
    await expect(page.locator(".chat-answer")).to_have_text("中文正文")
    assert requests == [{"message": "如何配平"}] * 4


async def test_leave_and_switch(page, paused_answer):
    await page.goto("/student/chat")
    await sign_in(page, "student01")
    await ask(page)
    await expect(page.get_by_text("首段")).to_be_visible()
    await page.get_by_role("link", name="题库").click()
    await asyncio.wait_for(paused_answer.wait(), 4)
    await page.get_by_role("link", name="对话").click()
    await expect(page.get_by_text("上次回答未完成")).to_be_visible()
    await page.evaluate("sessionStorage.clear()")
    await page.reload()
    await sign_in(page, "teacher01")
    await expect(page.locator(".chat-empty")).to_be_visible()


async def test_markdown_stream(page, monkeypatch):
    resume = asyncio.Event()

    async def markdown(model, message):
        yield "## 水\n\n**H2O**"
        await resume.wait()
        yield "\n\n- SO4^2-\n- `H2O`\n\n2H2 + O2 -> 2H2O\n\n"
        yield "<img src=x onerror=alert(1)>\n\n![外部图片](https://example.invalid/x)"

    monkeypatch.setattr(chat.agent, "answer", markdown)
    await page.goto("/student/chat")
    await sign_in(page)
    await ask(page, "**H2O**")
    answer = page.locator(".chat-answer")
    try:
        await expect(answer.locator("h2")).to_have_text("水")
        await expect(answer.locator("strong sub")).to_have_text("2")
        await expect(page.get_by_label("问题", exact=True)).to_be_disabled()
    finally:
        resume.set()
    await expect(page.get_by_label("问题", exact=True)).to_be_enabled()
    await expect(answer.locator("li sup")).to_have_text("2-")
    await expect(answer.locator("code")).to_have_text("H2O")
    await expect(answer.locator("code sub, img, script")).to_have_count(0)
    await expect(answer.locator(".equation .katex")).to_be_visible()
    await expect(page.locator(".chat-question")).to_have_text("**H2O**")


async def test_history_retry(page):
    await page.route("**/api/chat/history", lambda route: route.fulfill(status=503, body=""), times=1)
    await page.goto("/student/chat")
    await sign_in(page, "student01")
    await expect(page.get_by_text("暂时无法读取对话历史")).to_be_visible()
    await page.get_by_role("button", name="重新加载").click()
    await expect(page.locator(".chat-empty")).to_be_visible()
