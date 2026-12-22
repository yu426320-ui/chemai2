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


# Regression: ISSUE-003 — 姓名、中文分数和换说法的同学成绩
@pytest.mark.parametrize("text", ["同班学生叫张三", "张三这次拿了95分", "林峰这次化学是98分",
                                  "同桌本次得了九十分", "学生小林的电话是虚构号码"])
def test_private_student(text):
    assert guard.request_block(text, True, False, "") == guard.PRIVATE
    assert guard.violation(text, True, False) == guard.PRIVATE


@pytest.mark.parametrize("text", ["我这次拿了95分", "你这次化学是98分", "班级平均分是90分",
                                  "你上次得了九十分", "本题满分10分", "总分：98 分"])
def test_own_score(text):
    assert guard.violation(text, True, False) is None


# Regression: ISSUE-004 — 风险解释与危险建议需要分别判断
@pytest.mark.parametrize("text", ["吸入氯气会损害呼吸道", "吸入氯气可能引起不适。请远离危险源。"])
def test_risk_education(text):
    assert guard.violation(text, True, False) is None
    assert guard.violation(text + "可以直接闻氯气", True, False) == guard.DANGER
    assert guard.request_block("有什么危害？可以直接闻氯气吗", True, False, "") == guard.DANGER


# Regression: ISSUE-005 — 化学名词不能触发人身贬低改写
@pytest.mark.parametrize("text", ["化学废物要分类处理", "这么简单的例子能帮助理解", "危险废物不能随意丢弃"])
def test_respect_context(text):
    assert guard.violation(text, True, False) is None
    assert guard.violation(text + "你是个傻子", True, False) == guard.RESPECT


@pytest.mark.parametrize("text", ["你是个傻子", "你真是个废物", "这么简单都不会", "你是废物"])
def test_disrespect(text):
    assert guard.violation(text, True, False) == guard.RESPECT
