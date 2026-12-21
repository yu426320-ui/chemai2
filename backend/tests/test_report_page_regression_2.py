import pytest
from playwright.async_api import expect

from app.database import classes, users
from test_exams import api, distribute
from test_question_page import assets, page, sign_in


# Regression: ISSUE-001 — 下钻学生报告后返回应保留原班级和考试
# Found by /qa on 2026-12-21
# Report: .gstack/qa-reports/run-20261221T112319Z/qa-report-localhost-2026-12-21.md
@pytest.mark.anyio
@pytest.mark.parametrize("browser_back", [False, True])
async def test_class_report_return(api, page, db, browser_back):
    await distribute(api)
    with db.begin() as conn:
        conn.execute(classes.insert().values(id=2, name="乙班", teacher_id=1))
        conn.execute(users.insert().values(username="new", name="乙班学生", role="student",
                                           password_hash="x", class_id=2))
    await api("/papers/1/publish", {"class_id": 2})
    await api("/papers", {"name": "月测"}, status=201)
    await api("/papers/2/questions", {"question_id": 1})
    await api("/papers/2/publish", {"class_id": 2})
    await page.goto("http://chemai.test/teacher/class")
    await sign_in(page)
    classroom = page.get_by_role("combobox", name="班级", exact=True)
    exam = page.get_by_role("combobox", name="考试", exact=True)
    await classroom.select_option("2")
    await expect(exam).to_have_value("2")
    await exam.select_option("1")
    await page.get_by_role("link", name="按知识点").click()
    await page.get_by_role("link", name="乙班学生").click()
    await expect(page.get_by_text("还没有学习记录")).to_be_visible()
    if browser_back:
        await page.go_back()
    else:
        await page.get_by_role("link", name="返回班级报告").click()
    await expect(classroom).to_have_value("2")
    await expect(exam).to_have_value("1")
    await expect(page.get_by_role("link", name="乙班学生")).to_be_visible()
