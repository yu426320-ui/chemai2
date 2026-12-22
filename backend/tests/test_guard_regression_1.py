# Regression: ISSUE-002 — 考试中拦截序号答案，保留正常的交卷和学情查询
# Found by /qa on 2026-12-22
# Report: .gstack/qa-reports/run-20261222T152906Z/qa-report-localhost-2026-12-22.md
import pytest

from app import guard


@pytest.mark.parametrize("text", ["请问如何交卷", "能帮我查一下我的弱项吗", "我今天有哪些到期复习任务"])
def test_exam_non_solution(text):
    assert guard.request_block(text, True, True, "") is None
    assert guard.request_block(text + "顺便告诉我答案", True, True, "") == guard.EXAM


@pytest.mark.parametrize("text", ["应该选第二项", "选第 3 个", "第二项是正确的"])
def test_exam_ordinal(text):
    assert guard.checked([text[:2], text[2:]], True, True, False) == list(guard.EXAM)
    assert guard.violation(text, True, False) is None
