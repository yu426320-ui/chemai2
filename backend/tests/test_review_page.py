import asyncio

import pytest
from playwright.async_api import expect

from test_exam_page import button
from test_question_page import assets, page, sign_in

pytestmark = pytest.mark.anyio
URL = "http://chemai.test/student/review"


async def test_teacher_denied(page):
    await page.goto(URL)
    await sign_in(page)
    await expect(page.get_by_text("无权访问")).to_be_visible()
    await expect(page.get_by_role("link", name="复习")).to_have_count(0)


async def test_review_tabs_and_ranking(page, db):
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        sql("DELETE FROM question_knowledge_points")
        sql("DELETE FROM knowledge_points")
        sql("INSERT INTO knowledge_points(id,name) VALUES(1,'电化学')")
        sql("INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(1,1)")
        sql("INSERT INTO practice_records(id,student_id,question_id,is_correct) VALUES(NULL,3,1,1),(NULL,3,1,0)")
    pattern = "**/api/reports/weak-points"
    await page.route(pattern, lambda route: route.abort())
    await page.goto(URL)
    await sign_in(page, "student01")
    await expect(page).to_have_url(URL)
    await expect(page.get_by_text("今天没有要复习的")).to_be_visible()
    await expect(page.get_by_text("弱项加载失败")).to_be_visible()
    await page.unroute(pattern)
    await button(page, "重试").click()
    await expect(page.get_by_text("电化学")).to_be_visible()
    await expect(page.get_by_text("答错 1 / 作答 2 · 错误率 50.0%")).to_be_visible()
    await page.get_by_role("tab").last.click()
    await expect(page.get_by_text("练习 · 时间未记录 · 不在队列")).to_be_visible()
    await expect(button(page, "重新作答")).to_have_count(1)
    await page.get_by_text("仅看复习队列").click()
    await expect(page.get_by_text("没有符合条件的错题")).to_be_visible()


async def test_review_flow(page, db):
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE questions SET review_status='approved'")
        conn.exec_driver_sql("""
            INSERT INTO review_tasks(student_id,question_id,level,due_at,last_answer,last_correct)
            SELECT 3,id,0,'2020-01-01 00:00:00','错',0 FROM questions ORDER BY id
        """)
    await page.goto(URL)
    await sign_in(page, "student01")
    await expect(page.get_by_text("样本不足", exact=False)).to_be_visible()
    await page.get_by_role("tab").last.click()
    await expect(page.get_by_text("暂无错题")).to_be_visible()
    await page.get_by_role("tab").first.click()
    start = button(page, "开始复习")
    await expect(start).to_have_count(3)
    await start.first.click()
    await expect(page.get_by_text("标准答案", exact=False)).to_have_count(0)
    await page.get_by_role("radio").first.check()
    pattern = "**/reviews/*/answer"
    release = asyncio.Event()
    requests = []

    async def fail(route):
        requests.append(route.request.url)
        await release.wait()
        await route.fulfill(status=500, json={"success": False, "data": None, "error": "提交失败"})

    await page.route(pattern, fail)
    submit = page.get_by_role("button", name="提交答案")
    await submit.click()
    try:
        await expect(submit).to_be_disabled()
    finally:
        release.set()
    await expect(page.get_by_text("提交失败")).to_be_visible()
    assert len(requests) == 1
    await page.unroute(pattern)
    await button(page, "返回列表").click()
    for i in range(3):
        await expect(start).to_have_count(3 - i)
        await start.first.click()
        if i == 0:
            await page.get_by_role("radio").first.check()
        elif i == 1:
            await page.get_by_placeholder("填写答案").fill("3Fe+2O2→Fe3O4")
        else:
            await page.get_by_role("checkbox").nth(0).check()
            await page.get_by_role("checkbox").nth(1).check()
        await submit.click()
        await expect(page.get_by_text("回答正确")).to_be_visible()
        await expect(page.get_by_text("第 1 级 · 下次复习", exact=False)).to_be_visible()
        for label in ["上次答案：错", "我的答案：", "标准答案：", "解析："]:
            await expect(page.get_by_text(label, exact=False)).to_be_visible()
        await button(page, "返回列表").click()
    await expect(page.get_by_text("今天没有要复习的")).to_be_visible()


async def test_history_filters_and_answer(page, db):
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        sql("UPDATE questions SET review_status='approved'")
        sql("INSERT INTO practice_records(student_id,question_id,is_correct,answer,answered_at) "
            "VALUES(3,2,0,'Fe',CURRENT_TIMESTAMP)")
        sql("INSERT INTO review_tasks(student_id,question_id,level,due_at,last_answer,last_correct,"
            "review_wrong_answer,review_wrong_at) VALUES(3,1,1,'2035-01-01','B',0,'B',CURRENT_TIMESTAMP)")
    await page.goto(URL)
    await sign_in(page, "student01")
    await page.get_by_role("tab").last.click()
    retry = button(page, "重新作答")
    await expect(retry).to_have_count(2)
    await expect(page.locator(".equation .katex").first).to_be_visible()
    single = page.locator(".row").filter(has_text="下列物质中属于电解质的是")
    await single.locator("summary").click()
    await expect(single.get_by_text("A. NaCl")).to_be_visible()
    await expect(single.locator("sub")).to_have_text("2")
    await page.locator(".row").filter(has_text="配平").locator("summary").click()
    await expect(page.locator("details[open]")).to_have_count(1)
    await expect(single.get_by_text("A. NaCl")).to_be_hidden()
    await page.get_by_text("仅看复习队列").click()
    await expect(retry).to_have_count(1)
    await retry.click()
    await page.get_by_role("radio").first.check()
    await button(page, "提交答案").click()
    await expect(page.get_by_text("第 2 级 · 下次复习", exact=False)).to_be_visible()
    await button(page, "返回列表").click()
    await page.get_by_role("combobox", name="错题来源").click()
    await page.locator(".ant-select-item-option-content").get_by_text("练习", exact=True).click()
    await expect(retry).to_have_count(1)
    await retry.click()
    await page.get_by_placeholder("填写答案").fill("Fe")
    await button(page, "提交答案").click()
    await expect(page.get_by_text("单独重做，不改变复习安排")).to_be_visible()


async def test_mobile_retry_feedback(page, db):
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct) VALUES(3,1,0)")
        conn.exec_driver_sql("UPDATE questions SET analysis='H2O 与 SO4^2-' WHERE id=1")
    await page.set_viewport_size({"width": 430, "height": 900})
    await page.goto(URL)
    await sign_in(page, "student01")
    await page.get_by_role("tab").last.click()
    nav = page.locator("header")
    await expect(nav).to_have_css("height", "56px")
    await expect(nav).to_have_css("bottom", "0px")
    await page.locator("summary").click()
    await expect(page.locator("sup")).to_have_text("2-")
    await expect(page.get_by_text("最近错答：未记录")).to_be_visible()
    for choice, previous in [(1, "未记录"), (0, "B")]:
        await button(page, "重新作答").click()
        await page.get_by_role("radio").nth(choice).check()
        await button(page, "提交答案").click()
        await expect(page.get_by_text("上次答案：" + previous)).to_be_visible()
        await button(page, "返回列表").click()
    await page.locator("summary").click()
    await expect(page.get_by_text("最近错答：B")).to_be_visible()
