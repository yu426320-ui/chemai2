import pytest
from playwright.async_api import expect

from test_exam_page import STUDENT, button, open_exam
from test_exams import api, distribute, snapshot, submission
from test_question_page import assets, page, sign_in

pytestmark = pytest.mark.anyio

# Found by /qa on 2026-12-19
# Report: .gstack/qa-reports/run-20261219T205957Z/qa-report-localhost-2026-12-19.md


# Regression: ISSUE-001 — 交卷失败后查不到状态时，保留答案，只允许重查
@pytest.mark.parametrize("already_submitted", [True, False])
async def test_check_status_before_resubmitting(page, api, already_submitted):
    await open_exam(page, api)
    field = page.get_by_placeholder("填写答案")
    await field.fill("Cu")
    [attempt] = await api("/attempts", who="student01")
    path = f"/attempts/{attempt['id']}"
    if already_submitted:
        await api(path + "/submit", submission("A"), who="student01")
    else:
        await page.route("**/api" + path + "/submit", lambda route: route.abort(), times=1)

    await page.route("**/api" + path, lambda route: route.abort(), times=1)
    posts = []
    page.on("request", lambda r: posts.append(r) if r.url.endswith("/submit") else None)
    await button(page, "交卷").click()
    await button(page, "确认交卷").click()
    retry = button(page, "重新查询交卷状态")
    await expect(retry).to_be_visible(timeout=2500)
    await expect(button(page, "交卷")).to_have_count(0)
    await expect(field).to_have_value("Cu")
    await expect(field).to_be_disabled()
    if already_submitted:
        await expect(page.get_by_text("已判分，不能再次作答", exact=False)).to_be_visible()
    await retry.click()
    if already_submitted:
        await expect(page.get_by_text("总分 33.3 分", exact=True)).to_be_visible()
        await expect(button(page, "交卷")).to_have_count(0)
    else:
        await expect(button(page, "交卷")).to_be_enabled()
        await expect(field).to_be_enabled()
        await expect(field).to_have_value("Cu")
    assert len(posts) == 1


# Regression: ISSUE-001 — 确认仍在作答后，可以清空答案并取消交白卷
async def test_cancel_blank_after_submit_failure(page, api, db):
    await open_exam(page, api)
    field = page.get_by_placeholder("填写答案")
    await field.fill("Cu")
    await page.route("**/api/attempts/*/submit", lambda route: route.abort(), times=1)
    await button(page, "交卷").click()
    await button(page, "确认交卷").click()
    await expect(page.get_by_role("dialog")).to_have_count(0)
    await expect(field).to_have_value("Cu")
    await field.clear()
    await expect(page.get_by_text("已答 0 / 共 3 题")).to_be_visible()
    await button(page, "交卷").click()
    await button(page, "确认交卷").click()
    await expect(button(page, "确认交白卷")).to_be_visible()
    await button(page, "继续作答").click()
    await expect(page.get_by_role("dialog")).to_have_count(0)
    await expect(button(page, "交卷")).to_be_enabled()
    assert not snapshot(db)[1]


# Regression: ISSUE-002 — 列表请求失败后可在当前页面重新加载
async def test_retry_exam_list(page, api):
    await distribute(api)
    await page.route("**/api/attempts?page=1", lambda route: route.fulfill(
        status=503, json={"success": False, "data": None, "error": "Service unavailable"},
    ), times=1)
    await page.goto(STUDENT)
    await sign_in(page, "student01")
    await expect(page.get_by_text("考试列表加载失败")).to_be_visible(timeout=2500)
    await expect(page.get_by_text("Service unavailable")).to_have_count(0)
    await button(page, "重试").click()
    await expect(button(page, "开始作答")).to_be_visible()
    await expect(page.get_by_text("考试列表加载失败")).to_have_count(0)
