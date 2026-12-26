# Regression: ISSUE-001 — 练习或错题页刷新后重试丢失场景
# Found by /qa on 2026-12-22
# Report: .gstack/qa-reports/run-20261222T142418Z/qa-report-localhost-2026-12-22.md
import asyncio
import re

import pytest
from playwright.async_api import expect

from app import chat
from test_chat_page import ask, assets, page, server, sign_in


@pytest.mark.anyio
@pytest.mark.parametrize(("scene", "entry"), [
    ("practice", "practice"), ("mistake", "mistake"),
    ("practice", None), ("mistake", "practice"), (None, "mistake"),
])
async def test_retry_interrupted_scene(page, monkeypatch, scene, entry):
    started = asyncio.Event()
    original = chat.agent.answer

    async def pause(model, messages):
        started.set()
        await asyncio.Event().wait()
        yield "未完成"

    monkeypatch.setattr(chat.agent, "answer", pause)
    await page.goto("/student/chat")
    await sign_in(page, "student01")
    await expect(page.get_by_label("问题", exact=True)).to_be_enabled()
    if scene:
        await page.goto(f"/student/chat?scene={scene}")
    await ask(page, "这题从哪开始")
    await asyncio.wait_for(started.wait(), 5)
    if entry == scene:
        await page.reload()
    else:
        await page.goto("/student/chat" + (f"?scene={entry}" if entry else ""))
    await expect(page.get_by_text("上次回答未完成")).to_be_visible()
    monkeypatch.setattr(chat.agent, "answer", original)
    async with page.expect_request("**/api/chat") as retry:
        await page.get_by_role("button", name=re.compile(r"重\s*试")).click()
    expected = {"message": "这题从哪开始"}
    if scene:
        expected["scene"] = scene
    assert (await retry.value).post_data_json == expected
    await expect(page.locator(".chat-answer")).to_contain_text("模拟回答")
    async with page.expect_request("**/api/chat") as fresh:
        await ask(page, "继续讲解")
    assert (await fresh.value).post_data_json.get("scene") == entry
