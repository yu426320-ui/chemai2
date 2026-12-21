import pytest
from playwright.async_api import expect

from test_question_page import assets, page, sign_in


# Regression: ISSUE-001 — 紧凑方程式的加号和系数被渲染成上下标
# Found by /qa on 2026-12-21
# Report: .gstack/qa-reports/run-20261221T021826Z/qa-report-localhost-2026-12-21.md
@pytest.mark.anyio
@pytest.mark.parametrize("compact,spaced", [
    ("3Fe+2O2→Fe3O4", "3Fe + 2O2 → Fe3O4"),
    ("Fe^3++3OH^-→Fe(OH)3", "Fe^3+ + 3OH^- → Fe(OH)3"),
])
async def test_equation_feedback(page, db, compact, spaced):
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE questions SET review_status='draft'")
        conn.exec_driver_sql("UPDATE questions SET review_status='approved', answer=? WHERE id=2", (spaced,))
    await page.goto("http://chemai.test/student/practice")
    await sign_in(page, "student01")
    await page.get_by_placeholder("填写答案").fill(compact)
    await page.get_by_role("button", name="提交答案").click()
    await expect(page.get_by_text("回答正确")).to_be_visible()
    actual, standard = await page.get_by_role("status").locator(".katex-html").all_text_contents()
    assert actual == standard
