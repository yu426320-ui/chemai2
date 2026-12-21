import asyncio

import pytest
from playwright.async_api import expect

from test_exam_page import button
from test_question_page import assets, page, sign_in

pytestmark = pytest.mark.anyio
URL = "http://chemai.test/student/practice"


async def test_practice_denied(page):
    await page.goto(URL)
    await sign_in(page)
    await expect(page.get_by_text("无权访问")).to_be_visible()
    await expect(page.get_by_role("link", name="练习")).to_have_count(0)


async def test_practice_flow(page, db):
    await page.set_viewport_size({"width": 390, "height": 844})
    release = asyncio.Event()

    async def pause(route):
        await release.wait()
        await route.abort()

    load = "**/practice/next"
    await page.route(load, pause, times=1)
    await page.goto(URL)
    await sign_in(page, "student01")
    try:
        await expect(page.get_by_text("正在加载练习题…")).to_be_visible()
    finally:
        release.set()
    await expect(page.get_by_text("加载失败", exact=False)).to_be_visible()
    await button(page, "重试").click()
    await expect(page.get_by_text("先做几道题，系统才能找到你的弱项")).to_be_visible()
    await expect(page.get_by_text("标准答案", exact=False)).to_have_count(0)
    radio = page.get_by_role("radio").first
    await radio.check()
    send = "**/practice/answer"
    release.clear()
    await page.route(send, pause, times=1)
    submit = page.get_by_role("button", name="提交答案")
    await submit.click()
    try:
        await expect(submit).to_be_disabled()
    finally:
        release.set()
    await expect(page.get_by_text("提交失败", exact=False)).to_be_visible()
    await expect(radio).to_be_checked()
    retry = page.get_by_role("button", name="重试提交")
    await expect(retry).to_be_enabled()
    await retry.click()
    await expect(page.get_by_text("回答正确")).to_be_visible()
    with db.begin() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM practice_records").scalar() == 1
        conn.exec_driver_sql("UPDATE questions SET review_status='approved'")
    await button(page, "下一题").click()
    await page.get_by_placeholder("填写答案").fill("3Fe+2O2→Fe3O4")
    await expect(page.get_by_text("回答正确")).to_have_count(0)
    await submit.click()
    await expect(page.get_by_text("回答正确")).to_be_visible()
    await button(page, "下一题").click()
    await page.get_by_role("checkbox").first.check()
    await submit.click()
    await expect(page.get_by_text("回答错误")).to_be_visible()
    await expect(page.get_by_text("标准答案：AB")).to_be_visible()
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE questions SET review_status='draft'")
    await button(page, "下一题").click()
    await expect(page.get_by_text("暂无题")).to_be_visible()


async def test_practice_reload(page, db):
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct) "
                             "VALUES(3,1,0),(3,1,0),(3,1,1)")
    await page.goto(URL)
    await sign_in(page, "student01")
    await page.get_by_role("radio").first.check()
    await button(page, "提交答案").click()
    await expect(page.get_by_text("回答正确")).to_be_visible()
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        sql("UPDATE questions SET review_status='approved'")
        sql("UPDATE questions SET difficulty=1 WHERE id=3")
        sql("INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(3,1)")
    await page.reload()
    await expect(page.get_by_placeholder("填写答案")).to_be_visible()
    await expect(page.get_by_text("难度 2 / 3")).to_be_visible()
