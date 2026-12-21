# Regression: ISSUE-001 — 节点详情缺少直接关联题目数
# Found by /qa on 2026-12-21
# Report: .gstack/qa-reports/run-20261221T003230Z/qa-report-localhost-2026-12-21.md
import pytest
from playwright.async_api import expect

from test_exam_page import button
from test_question_page import assets, page, sign_in


@pytest.mark.anyio
async def test_question_count_after_merge(page, db):
    with db.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(1,2)"
        )
    await page.goto("http://chemai.test/teacher/knowledge")
    await sign_in(page)
    count = page.locator(".ant-descriptions-item").filter(has_text="关联题目数")
    await expect(count).to_contain_text("2")
    await button(page, "合并到其他知识点").click()
    await page.get_by_role("combobox").click()
    await page.locator(".ant-select-item-option").filter(has_text="氧化还原反应").click()
    await button(page, "确认合并").click()
    await expect(count).to_contain_text("3")
