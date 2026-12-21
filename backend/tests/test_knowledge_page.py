import pytest
from playwright.async_api import expect

from test_exam_page import button
from test_question_page import assets, page, reject, sign_in

pytestmark = pytest.mark.anyio
URL = "http://chemai.test/teacher/knowledge"


async def test_student_forbidden(page):
    await page.goto(URL)
    await sign_in(page, "student01")
    await expect(page.get_by_text("无权访问")).to_be_visible()
    await expect(page.get_by_role("link", name="知识点")).to_have_count(0)


async def test_build_tree(page, db):
    with db.begin() as conn:
        conn.exec_driver_sql("DELETE FROM question_knowledge_points")
        conn.exec_driver_sql("DELETE FROM knowledge_points")
    await page.goto(URL)
    await sign_in(page)
    await expect(page.get_by_text("还没有知识点", exact=False)).to_be_visible()
    for name in ["电化学", "电解池"]:
        await button(page, "新建知识点").click()
        await page.get_by_placeholder("例如：氧化还原").fill(name)
        if name == "电解池":
            await page.get_by_role("combobox").click()
            await page.locator(".ant-select-item-option").filter(has_text="电化学").click()
            await page.get_by_placeholder("每行一个，可不填").fill("电解装置")
        await button(page, "确认创建").click()
        await expect(page.get_by_role("heading", name=name + " #", exact=False)).to_be_visible()
    await page.reload()
    await page.locator(".ant-tree-title").filter(has_text="电解池").click()
    await expect(page.get_by_text("电解装置")).to_be_visible()
    await expect(page.locator(".ant-descriptions")).to_contain_text("电化学")


async def test_merge_refresh(page):
    await page.goto(URL)
    await sign_in(page)
    merge = button(page, "合并到其他知识点")
    await merge.click()
    await button(page, "取消").click()
    await merge.click()
    await page.get_by_role("combobox").click()
    await expect(page.locator(".ant-select-item-option-disabled")).to_have_count(1)
    await page.locator(".ant-select-item-option").filter(has_text="氧化还原反应").click()
    await page.route("**/api/knowledge-points", lambda route: reject(route, 500), times=1)
    await button(page, "确认合并").click()
    await expect(page.get_by_text("已合并到", exact=False)).to_be_visible()
    await button(page, "重试").click()
    await expect(page.get_by_role("heading", name="氧化还原反应 #2")).to_be_visible()
    await expect(page.locator(".ant-tree-title")).to_have_count(1)
    await expect(page.locator(".ant-tag")).to_have_text("氧化还原")


async def test_expired_target(page):
    await page.goto(URL)
    await sign_in(page)
    await button(page, "合并到其他知识点").click()
    await page.get_by_role("combobox").click()
    await page.locator(".ant-select-item-option").filter(has_text="氧化还原反应").click()
    await page.route("**/api/knowledge-points/1/merge", lambda route: reject(route, 404), times=1)
    await button(page, "确认合并").click()
    await expect(page.get_by_text("拒绝访问")).to_be_visible()
    await expect(page.locator(".ant-tree-title")).to_have_count(2)
