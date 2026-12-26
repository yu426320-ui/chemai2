import re

import pytest
from playwright.async_api import expect

from test_exams import api, distribute, snapshot, submission
from test_question_page import assets, page, sign_in

pytestmark = pytest.mark.anyio
TEACHER = "http://chemai.test/teacher/exams"
STUDENT = "http://chemai.test/student/exams"


@pytest.mark.parametrize("username,target,other,empty", [
    ("teacher01", TEACHER, STUDENT, "还没有试卷"),
    ("student01", STUDENT, TEACHER, "暂无考试"),
])
async def test_exam_access(page, username, target, other, empty):
    await page.goto(target)
    await sign_in(page, username)
    await expect(page).to_have_url(target)
    await expect(page.get_by_text(empty)).to_be_visible()
    await page.goto(other)
    await expect(page.get_by_text("无权访问")).to_be_visible()
    await page.get_by_role("link", name="返回题库").click()
    await expect(page.locator("tbody tr[data-row-key]").first).to_be_visible()
    await page.locator(f'header a[href="{target.removeprefix("http://chemai.test")}"]').click()
    await expect(page.get_by_text(empty)).to_be_visible()


def button(page, name):
    return page.get_by_role("button", name=re.compile(r"^" + r"\s*".join(name) + "$"))


async def publish(page, added):
    dialog = page.get_by_role("dialog")
    await dialog.get_by_role("combobox").click()
    await page.locator(".ant-select-item-option").filter(has_text="高一").click()
    await expect(dialog.get_by_text("班级共 2 人")).to_be_visible()
    await button(dialog, "确认发布").click()
    await expect(page.get_by_text(f"发布成功，新增 {added} 人")).to_be_visible()


async def test_teacher_flow(page, db):
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE questions SET review_status='approved',analysis='私有解析' WHERE id=3")
    await page.goto(TEACHER)
    await sign_in(page)
    await button(page, "新建试卷").click()
    await page.get_by_placeholder("试卷名称").fill("周测")
    dialog = page.get_by_role("dialog", name="新建试卷")
    create = button(dialog, "创建试卷")
    await expect(create).to_be_enabled()
    await dialog.evaluate("el => Promise.all(el.getAnimations().map(a => a.finished))")
    async with page.expect_response(lambda r: r.url.endswith("/api/papers") and r.request.method == "POST") as created:
        await create.click()
    assert (await created.value).status == 201
    await expect(button(page, "发布试卷")).to_be_disabled()
    await expect(button(page, "加入试卷")).to_have_count(2)
    await page.get_by_role("combobox", name="难度").click()
    await page.locator(".ant-select-item-option").filter(has_text="难度 2").click()
    await expect(button(page, "加入试卷")).to_have_count(1)
    await button(page, "加入试卷").click()
    await expect(button(page, "已加入")).to_be_visible()
    await page.get_by_role("combobox", name="难度").click()
    await page.locator(".ant-select-item-option").filter(has_text="难度 3").click()
    search = page.get_by_placeholder("搜索题干")
    await search.fill("电解质")
    await expect(page.get_by_text("没有符合条件的题目")).to_be_visible()
    await search.fill("氧化")
    await button(page, "加入试卷").click()
    await expect(button(page, "移出试卷")).to_have_count(2)
    await button(page, "移出试卷").first.click()
    await expect(button(page, "移出试卷")).to_have_count(1)
    await button(page, "学生视角预览").click()
    await expect(page.get_by_text("A. 氧化剂得电子")).to_be_visible()
    await expect(page.get_by_text("私有解析")).to_have_count(0)
    await button(page, "发布试卷").click()
    await publish(page, 2)
    await button(page, "查看试卷").click()
    await expect(page.get_by_text("已发布 · 只读")).to_be_visible()
    for name in ["移出试卷", "发布试卷", "再发布"]:
        await expect(button(page, name)).to_have_count(0)
    await button(page, "返回列表").click()
    await button(page, "再发布").click()
    await publish(page, 0)


async def open_exam(page, api):
    await distribute(api)
    await page.goto(STUDENT)
    await sign_in(page, "student01")
    await button(page, "开始作答").click()
    await expect(page.get_by_text("已答 0 / 共 3 题")).to_be_visible()


async def test_student_flow(page, api, db):
    await open_exam(page, api)
    await page.get_by_placeholder("填写答案").fill("刷新前")
    await page.reload()
    await button(page, "继续作答").click()
    await expect(page.get_by_placeholder("填写答案")).to_have_value("")
    await page.get_by_text("A. 氧化剂得电子").click()
    await page.get_by_text("B. 还原剂失电子").click()
    await page.get_by_text("A. NaCl").click()
    await expect(page.get_by_text("已答 2 / 共 3 题")).to_be_visible()
    await button(page, "交卷").click()
    await expect(page.get_by_text("还有 1 题没答", exact=False)).to_be_visible()
    await button(page, "继续作答").click()
    assert not snapshot(db)[1]
    await page.get_by_placeholder("填写答案").fill("Fe")
    await button(page, "交卷").click()
    await button(page, "确认交卷").click()
    await expect(page.get_by_text("总分 66.7 分")).to_be_visible()
    await expect(page.get_by_text("解析：暂无解析")).to_have_count(3)
    await expect(page.get_by_text("标准答案：AB")).to_be_visible()
    await page.route("**/api/wrong-questions?review=true*", lambda route: route.abort(), times=1)
    await button(page, "看错题").click()
    await expect(page.get_by_text("错题加载失败")).to_be_visible()
    await button(page, "重试").click()
    await expect(page.get_by_role("tab", name="全部错题")).to_have_attribute("aria-selected", "true")
    await page.get_by_text("查看错答与解析").click()
    await expect(page.get_by_text("最近错答：Fe")).to_be_visible()
    await expect(button(page, "重新作答")).to_be_visible()
    await expect(page.get_by_text("考试 · ", exact=False)).to_be_visible()
    await button(page, "返回结果").click()
    await button(page, "返回列表").click()
    await button(page, "查看结果").click()
    await expect(page.get_by_text("总分 66.7 分")).to_be_visible()
    await expect(button(page, "交卷")).to_have_count(0)
    assert [row.answer for row in snapshot(db)[1]] == ["A", "Fe", "AB"]


async def test_blank_confirm(page, api, db):
    await open_exam(page, api)
    await button(page, "交卷").click()
    await button(page, "确认交卷").click()
    await expect(button(page, "确认交白卷")).to_be_visible()
    assert not snapshot(db)[1]
    await button(page, "确认交白卷").click()
    await expect(page.get_by_text("总分 0.0 分")).to_be_visible()
    await expect(page.get_by_text("我的答案：未作答")).to_have_count(3)
    assert [row.answer for row in snapshot(db)[1]] == ["", "", ""]


async def test_read_result_retry(page, api):
    path = await distribute(api)
    await api(path + "/start", {}, who="student01")
    await api(path + "/submit", submission("A", "3Fe+2O2→Fe3O4", "AB"), who="student01")
    await page.route("**/api/attempts/*/result", lambda route: route.abort(), times=1)
    posts = []
    page.on("request", lambda r: posts.append(r) if r.url.endswith("/submit") else None)
    await page.goto(STUDENT)
    await sign_in(page, "student01")
    await button(page, "查看结果").click()
    await expect(page.get_by_text("结果加载失败")).to_be_visible()
    await button(page, "重试").click()
    await expect(page.get_by_text("总分 100.0 分")).to_be_visible()
    await button(page, "全部错题").click()
    await expect(page.get_by_text("暂无错题")).to_be_visible()
    assert not posts


async def test_grade_failure(page, api, db):
    await open_exam(page, api)
    with db.begin() as conn:
        conn.exec_driver_sql("""
            CREATE TRIGGER fail_grade BEFORE UPDATE OF is_correct ON attempt_answers
            BEGIN SELECT RAISE(ABORT, 'fail'); END
        """)
    await page.get_by_placeholder("填写答案").fill("Cu")
    await button(page, "交卷").click()
    await button(page, "确认交卷").click()
    await expect(page.get_by_text("答案已收，判分没完成")).to_be_visible()
    await expect(page.get_by_text("总分")).to_have_count(0)
    await expect(page.get_by_text("标准答案")).to_have_count(0)
    with db.begin() as conn:
        conn.exec_driver_sql("DROP TRIGGER fail_grade")
    async with page.expect_request("**/api/attempts/*/submit") as request:
        await button(page, "重试判分").click()
    assert (await request.value).post_data is None
    await expect(page.get_by_text("总分 0.0 分")).to_be_visible()
    await expect(page.get_by_text("我的答案：Cu")).to_be_visible()


async def test_stale_window(page, api, db):
    await open_exam(page, api)
    other = await page.context.new_page()
    other.set_default_timeout(8000)
    await other.goto(STUDENT)
    await sign_in(other, "student01")
    await button(other, "继续作答").click()
    posts = []
    other.on("request", lambda r: posts.append(r) if r.url.endswith("/submit") else None)
    for window, answer in [(page, "原答案"), (other, "迟到的答案")]:
        await window.get_by_placeholder("填写答案").fill(answer)
        await button(window, "交卷").click()
        await button(window, "确认交卷").click()
        await expect(window.get_by_text("总分 0.0 分")).to_be_visible()
    await expect(other.get_by_text("已判分，不能再次作答")).to_be_visible()
    await expect(other.get_by_text("我的答案：原答案")).to_be_visible()
    assert len(posts) == 1 and snapshot(db)[1][1].answer == "原答案"
    await other.reload()
    await expect(other.get_by_text("已判分", exact=True)).to_be_visible()
    for name in ["开始作答", "继续作答", "交卷"]:
        await expect(button(other, name)).to_have_count(0)
