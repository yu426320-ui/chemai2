import pytest
from playwright.async_api import expect

from app.database import questions, users
from test_question_page import assets, create_question, page, sign_in

pytestmark = pytest.mark.anyio
BANK = "http://chemai.test/teacher/questions"

# Found by /qa on 2026-12-14
# Report: .gstack/qa-reports/run-20261214T100009Z/qa-report-localhost-2026-12-14.md


# Regression: ISSUE-001 — 从首页登录后应能直接使用题库
async def test_login_from_root(page):
    await page.goto("http://chemai.test/")
    await sign_in(page)
    await expect(page).to_have_url(BANK)
    await expect(page.locator("tbody tr[data-row-key]")).to_have_count(3)


# Regression: ISSUE-002 — 重载或提交时角色已变更，旧的写入口应消失
@pytest.mark.parametrize("action", ["reload", "submit"])
async def test_changed_role(page, db, action):
    await page.goto(BANK)
    await sign_in(page, "admin01")
    rows = page.locator("tbody tr[data-row-key]")
    await expect(rows).to_have_count(3)
    with db.begin() as conn:
        conn.execute(users.update().where(users.c.username == "admin01").values(
            role="student", class_id=1, name="转为学生",
        ))
    if action == "reload":
        await page.reload()
    else:
        await create_question(page, "不应保存")
        await expect(page.get_by_text("无权执行此操作")).to_be_visible()
    await expect(rows).to_have_count(1)
    await expect(page.get_by_role("button", name="新建题目")).to_have_count(0)
    await expect(page.get_by_text("转为学生")).to_be_visible()
    await expect(page.get_by_text("审核状态")).to_have_count(0)


# Regression: ISSUE-003 — 服务异常不能被描述为密码错误
async def test_login_service_error(page):
    await page.route("**/api/auth/login", lambda route: route.fulfill(
        status=500, json={"success": False, "data": None, "error": "服务器内部错误"},
    ), times=1)
    await page.goto("http://chemai.test/login")
    await sign_in(page)
    await expect(page.get_by_text("登录服务暂时不可用，请稍后重试")).to_be_visible()
    await sign_in(page)
    await expect(page).to_have_url(BANK)


# Regression: ISSUE-004 — 学生应能在空题库重查新通过的题
async def test_student_empty_reload(db, page):
    with db.begin() as conn:
        conn.execute(questions.update().values(review_status="draft"))
    await page.goto(BANK)
    await sign_in(page, "student01")
    await expect(page.get_by_text("还没有已通过的题目，请稍后刷新")).to_be_visible()
    with db.begin() as conn:
        conn.execute(questions.update().where(questions.c.id == 1).values(review_status="approved"))
    await page.get_by_role("button", name="刷新列表").click()
    await expect(page.locator("tbody tr[data-row-key]")).to_have_count(1)
