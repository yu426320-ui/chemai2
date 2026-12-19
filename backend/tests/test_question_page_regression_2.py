import pytest
from playwright.async_api import expect

from app.database import questions
from test_question_page import assets, button, page, reject, sign_in

pytestmark = pytest.mark.anyio
BANK = "http://chemai.test/teacher/questions"

# Found by /qa on 2026-12-19
# Report: .gstack/qa-reports/run-20261219T185320Z/qa-report-localhost-2026-12-19.md


@pytest.fixture(scope="module", autouse=True)
def development_build():
    # 复用页面夹具，启用 React 开发模式的严格检查。
    with pytest.MonkeyPatch.context() as env:
        env.setenv("NODE_ENV", "development")
        yield


# Regression: ISSUE-005 — React 开发模式重复挂载时也应回填原题
async def test_edit_prefills_blank(page):
    await page.goto(BANK)
    await sign_in(page)
    await button(page.locator("tbody tr").filter(has_text="配平"), "编辑").click()
    await expect(page.get_by_placeholder("请输入题干")).to_have_value("配平：Fe + O2 → Fe3O4")
    await expect(page.get_by_placeholder("单选填字母", exact=False)).to_have_value("3Fe + 2O2 → Fe3O4")
    await expect(page.get_by_placeholder("请输入选项内容")).to_have_count(0)


# Regression: ISSUE-002 — 编辑期间原题通过，未保存内容仍可复制
async def test_review_during_edit(page, db):
    await page.goto(BANK)
    await sign_in(page)
    draft = page.locator("tbody tr").filter(has_text="配平")
    await button(draft, "编辑").click()
    field = page.get_by_placeholder("请输入题干")
    await field.fill("尚未保存的内容")
    with db.begin() as conn:
        conn.execute(questions.update().where(questions.c.id == 2).values(review_status="approved"))
    await button(page, "保存修改").click()
    await expect(draft).to_contain_text("已通过")
    await expect(field).to_be_visible()
    await expect(field).to_have_value("尚未保存的内容")
    await expect(button(page, "保存修改")).to_be_disabled()


# Regression: ISSUE-003 — 刷新返回 403 时保留写入成功提示
async def test_review_refresh_forbidden(page):
    await page.goto(BANK)
    await sign_in(page)
    draft = page.locator("tbody tr").filter(has_text="配平")
    await expect(draft).to_be_visible()
    await page.route("**/api/questions", lambda route: reject(route, 403), times=1)
    await button(draft, "通过").click()
    await expect(page.get_by_role("alert")).to_contain_text("题目已审核，列表刷新失败")
    await expect(page.get_by_role("alert")).to_contain_text("拒绝访问")
    await button(page, "重试").click()
    await expect(draft).to_contain_text("已通过")


# Regression: ISSUE-004 — 取消编辑后清除抽屉错误
async def test_cancel_after_invalid_edit(page):
    await page.goto(BANK)
    await sign_in(page)
    await button(page.locator("tbody tr").filter(has_text="配平"), "编辑").click()
    await page.route("**/api/questions/2", lambda route: reject(route, 422), times=1)
    await button(page, "保存修改").click()
    await expect(page.get_by_text("拒绝访问")).to_be_visible()
    await button(page, "取消").click()
    await expect(page.get_by_text("拒绝访问")).not_to_be_visible()
