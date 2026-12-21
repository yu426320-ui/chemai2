from datetime import UTC, datetime, timedelta

import pytest
from playwright.async_api import expect

from app.database import attempts, papers
from test_question_page import assets, page, sign_in


# Regression: ISSUE-001 — 同日判分的每个折线点均应显示对应成绩
# Found by /qa on 2026-12-21
# Report: .gstack/qa-reports/run-20261221T110549Z/qa-report-localhost-2026-12-21.md
@pytest.mark.anyio
async def test_same_day_score_tooltips(page, db):
    await page.set_viewport_size({"width": 360, "height": 800})
    with db.begin() as conn:
        for i, score in enumerate([33.3, 66.7], 1):
            stamp = datetime(2026, 12, 20, 3, tzinfo=UTC) + timedelta(minutes=i)
            conn.execute(papers.insert().values(id=i, name=f"测验{i}", created_by=1, status="published"))
            conn.execute(attempts.insert().values(
                paper_id=i, class_id=1, student_id=3, status="graded",
                published_at=stamp, submitted_at=stamp, graded_at=stamp, score=score,
            ))
    await page.goto("http://chemai.test/student/report")
    await sign_in(page, "student01")
    points = page.locator(".recharts-line-dot")
    await expect(points).to_have_count(2)
    for point, expected in [(points.last, "66.7"), (points.first, "33.3")]:
        await point.hover()
        await expect(page.locator(".recharts-tooltip-wrapper")).to_contain_text(expected)
