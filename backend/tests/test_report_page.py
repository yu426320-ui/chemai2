import asyncio

import pytest
from playwright.async_api import expect

from app.database import classes, users
from test_exams import api, distribute, submission
from test_question_page import assets, page, sign_in

pytestmark = pytest.mark.anyio
ROOT = "http://chemai.test"
PERSONAL = ROOT + "/student/report"
CLASS = ROOT + "/teacher/class"


async def test_published_paper_result(page, api):
    path = await distribute(api)
    await api(path + "/start", {}, who="student01")
    await api(path + "/submit", submission("B"), who="student01")
    await page.goto(ROOT + "/teacher/exams")
    await sign_in(page, "teacher01")
    await page.get_by_role("button", name="看结果").click()
    await page.get_by_role("dialog").get_by_role("link").click()
    await page.get_by_role("button", name="查看答卷").click()
    await expect(page.get_by_text("学生答案：B")).to_be_visible()
    await expect(page.get_by_role("button", name="看错题")).to_have_count(0)


async def test_student_report(page, db, api):
    await page.set_viewport_size({"width": 360, "height": 780})
    await page.goto(CLASS)
    await sign_in(page, "student01")
    await expect(page.get_by_text("无权访问")).to_be_visible()
    await page.get_by_role("link", name="返回我的考试").click()
    await expect(page).to_have_url(ROOT + "/student/exams")
    pattern = "**/api/reports/student"
    await page.route(pattern, lambda route: route.abort())
    await page.get_by_role("link", name="报告").click()
    await expect(page.get_by_text("加载失败")).to_be_visible()
    await page.unroute(pattern)
    await page.get_by_text("重新加载").click()
    await expect(page.get_by_text("还没有学习记录")).to_be_visible()
    await expect(page.get_by_role("link", name="先做几道题")).to_be_visible()
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct) VALUES(3,1,0)")
    await page.reload()
    await expect(page.get_by_text("样本不足")).to_be_visible()
    path = await distribute(api)
    await api(path + "/start", {}, who="student01")
    await api(path + "/submit", submission("B"), who="student01")
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE review_tasks SET due_at='2020-01-01 00:00:00'")
        conn.exec_driver_sql("INSERT INTO knowledge_points(id,name) VALUES(3,'甲'),(4,'乙')")
        conn.exec_driver_sql("INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(1,3),(1,4),(1,2)")
    await page.reload()
    await expect(page.locator("dd")).to_have_text(["0.0%", "0.0", "3"])
    await expect(page.locator(".weak-points strong")).to_have_count(3)
    await expect(page.locator(".recharts-line-dot")).to_be_visible()
    await expect(page.locator(".values b")).to_have_text("0.0 分")
    assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    await page.locator(".recharts-line-dot").hover()
    await expect(page.locator(".recharts-tooltip-wrapper")).to_contain_text("0.0")
    await page.get_by_role("link", name="去复习").click()
    await expect(page).to_have_url(ROOT + "/student/review")
    await page.goto(PERSONAL + "?student_id=invalid")
    await expect(page.get_by_text("加载失败")).to_be_visible()
    await expect(page.get_by_text("重新加载")).to_be_visible()
    assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")


async def test_teacher_report(api, page, db):
    await page.goto(CLASS)
    await sign_in(page)
    await expect(page.get_by_text("还没有考试记录")).to_be_visible()
    path = await distribute(api)
    await page.reload()
    await expect(page.get_by_text("暂无判分结果")).to_be_visible()
    await api(path + "/start", {}, who="student01")
    await api(path + "/submit", submission("A"), who="student01")
    await api("/papers", {"name": "月测"}, status=201)
    await api("/papers/2/questions", {"question_id": 1})
    await api("/papers/2/publish", {"class_id": 1})
    with db.begin() as conn:
        conn.execute(classes.insert().values(id=2, name="乙班", teacher_id=1))
    await page.reload()
    await expect(page.get_by_role("combobox", name="考试", exact=True)).to_have_value("2")
    await page.get_by_role("combobox", name="考试", exact=True).select_option("1")
    await expect(page.locator("dd")).to_have_text(["1/2", "0", "1"])
    await expect(page.locator(".recharts-wrapper")).to_have_count(2)
    await expect(page.get_by_text("未作答")).to_be_visible()
    await page.get_by_text("查看提交名单").click()
    await expect(page.locator("details")).to_contain_text("待作答")
    await expect(page.locator("details")).to_contain_text("已判分")
    await page.get_by_role("link", name="按知识点").click()
    await expect(page).to_have_url(CLASS + "#by-point")
    # 在图表的 ResizeObserver 更新前检查第一帧，避免漏掉短暂的横向溢出。
    await page.evaluate("""() => {
        window.addEventListener('resize', () => {
            window.fitsOnResize = document.documentElement.scrollWidth <= innerWidth
        }, {once: true})
    }""")
    await page.set_viewport_size({"width": 360, "height": 780})
    await page.wait_for_function("window.fitsOnResize !== undefined")
    assert await page.evaluate("window.fitsOnResize")
    assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    await page.get_by_role("link", name="李明").click()
    await expect(page).to_have_url(PERSONAL + "?student_id=3")
    await page.reload()
    await expect(page.locator(".values b")).to_have_text("33.3 分")
    with db.begin() as conn:
        conn.execute(classes.update().where(classes.c.id == 2).values(teacher_id=5))
        conn.execute(users.update().where(users.c.id == 3).values(class_id=2))
    await page.reload()
    await expect(page.get_by_text("无权访问")).to_be_visible()
    await expect(page.locator(".values")).to_have_count(0)


async def test_switch_class(api, page, db):
    await distribute(api)
    with db.begin() as conn:
        conn.execute(classes.insert().values(id=2, name="乙班", teacher_id=1))
    release = asyncio.Event()

    async def delay(route):
        await release.wait()
        await route.fallback()

    await page.route("**/api/reports/class?class_id=1", delay)
    async with page.expect_request("**/api/reports/class?class_id=1"):
        await page.goto(CLASS)
        await sign_in(page)
    await page.get_by_role("combobox", name="班级", exact=True).select_option("2")
    await expect(page.get_by_text("还没有考试记录")).to_be_visible()
    release.set()
    await page.wait_for_load_state("networkidle")
    await expect(page.get_by_text("还没有考试记录")).to_be_visible()
    await page.get_by_role("combobox", name="班级", exact=True).select_option("1")
    await expect(page.locator("dd")).to_have_text(["0/2", "0", "2"])


async def test_report_pagination(api, page, db):
    with db.begin() as conn:
        for i in range(20):
            conn.execute(users.insert().values(username=str(i), name=f"同学{i}", role="student",
                                               password_hash="x", class_id=1))
    await distribute(api)
    await page.goto(CLASS)
    await sign_in(page)
    await page.get_by_text("查看提交名单").click()
    await expect(page.locator("details .row")).to_have_count(20)
    await page.locator("details .ant-pagination-item-2").click()
    await expect(page.locator("details .row")).to_have_count(2)
    await expect(page.locator("details summary")).to_be_visible()
    await expect(page.locator("tbody tr")).to_have_count(20)
    await page.locator("section .ant-pagination-item-2").click()
    await expect(page.locator("tbody tr")).to_have_count(2)
    await expect(page.get_by_text("0/22")).to_be_visible()
