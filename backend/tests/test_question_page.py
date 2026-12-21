import asyncio
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.async_api import async_playwright, expect

from app.database import ROOT, questions, users
from app.main import app


pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
def assets():
    temp = ROOT / ".venv/tmp"
    temp.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=temp) as directory:
        subprocess.run(
            ["node", "node_modules/vite/bin/vite.js", "build", "--outDir", directory],
            cwd=ROOT / "frontend", check=True, timeout=60,
        )
        yield Path(directory)


@pytest.fixture
async def page(db, client, assets):
    # 浏览器只访问本次构建和临时库上的真实 FastAPI，绝不转发到开发服务。
    async def serve(route):
        request = route.request
        url = urlsplit(request.url)
        if url.netloc != "chemai.test":
            await route.abort()
        elif url.path.startswith("/api/"):
            response = await client.request(
                request.method, url.path + ("?" + url.query if url.query else ""), content=request.post_data_buffer,
                headers={key: value for key, value in request.headers.items()
                         if key in ("content-type", "authorization")},
            )
            await route.fulfill(
                status=response.status_code, json=response.json(),
                headers={k: v for k, v in response.headers.items() if k == "x-chemai-user"},
            )
        else:
            routes = ("/", "/about", "/teacher/questions", "/login", "/teacher/exams", "/teacher/knowledge",
                      "/student/exams", "/student/review", "/student/practice", "/student/report", "/teacher/class")
            name = "index.html" if url.path in routes else url.path.lstrip("/")
            await route.fulfill(path=assets / name)

    async with app.router.lifespan_context(app), async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel="msedge")
        context = await browser.new_context()
        page = await context.new_page()
        page.set_default_timeout(8000)
        await context.route("**/*", serve)
        yield page
        await browser.close()


async def sign_in(page, username="teacher01", password="test-only"):
    await page.get_by_label("账号").fill(username)
    await page.get_by_label("密码", exact=True).fill(password)
    await page.get_by_role("button", name=re.compile(r"登\s*录")).click()


async def test_question_page_refresh_and_create(db, page):
    await page.goto("http://chemai.test/teacher/questions")
    await expect(page).to_have_url("http://chemai.test/login")
    await sign_in(page, password="wrong")
    await expect(page.get_by_text("未授权", exact=True)).to_be_visible()
    await sign_in(page)
    await expect(page).to_have_url("http://chemai.test/teacher/questions")
    await expect(page.get_by_text("王老师")).to_be_visible()
    rows = page.locator("tbody tr[data-row-key]")
    await expect(rows).to_have_count(3)

    with db.begin() as conn:
        conn.execute(questions.update().where(questions.c.id == 1).values(content="临时库题干"))
    await page.reload()
    await expect(rows).to_have_count(3)
    await expect(page.get_by_text("临时库题干", exact=True)).to_be_visible()

    title = "水的化学式是？"
    await create_question(page, title)
    await expect(rows.first).to_contain_text(title)
    await page.reload()
    await expect(rows).to_have_count(4)
    await expect(rows.first).to_contain_text(title)
    await expect(page.get_by_text("王老师")).to_be_visible()


async def test_teacher_edits_question(page, db):
    await page.goto("http://chemai.test/teacher/questions")
    await sign_in(page)
    rows = page.locator("tbody tr[data-row-key]")
    edit = re.compile(r"编\s*辑")
    await expect(rows).to_have_count(3)
    await expect(rows.filter(has_text="已通过").get_by_role("button", name=edit)).to_have_count(0)
    await expect(rows.filter(has_text="草稿").get_by_role("button", name=edit)).to_be_visible()
    pending = rows.filter(has=page.get_by_text("待复核", exact=True))
    await pending.get_by_role("button", name=edit).click()
    content = page.get_by_placeholder("请输入题干")
    await expect(content).to_have_value("关于氧化还原反应，下列说法正确的是")
    await expect(page.get_by_placeholder("请输入选项内容")).to_have_count(3)
    await expect(page.get_by_placeholder("单选填字母", exact=False)).to_have_value("AB")
    point = page.get_by_label("知识点", exact=True)
    selected = page.locator(".ant-select-selection-item")
    await expect(selected.filter(has_text="氧化还原反应 #2")).to_be_visible()
    await point.click()
    await page.locator(".ant-select-tree-title").filter(has_text="氧化还原 #1").click()
    await content.click()
    await content.fill("修改后的多选题")
    await page.route("**/api/questions/3", lambda route: reject(route, 422), times=1)
    await page.get_by_role("button", name="保存修改").click()
    await expect(page.get_by_text("拒绝访问")).to_be_visible()
    await expect(content).to_have_value("修改后的多选题")
    await page.get_by_role("button", name="保存修改").click()
    await expect(pending).to_contain_text("修改后的多选题")
    await page.reload()
    await expect(rows).to_have_count(3)
    await expect(pending).to_contain_text("修改后的多选题")
    await pending.get_by_role("button", name=edit).click()
    await expect(selected.filter(has_text="氧化还原 #1")).to_be_visible()
    await expect(selected.filter(has_text="氧化还原反应 #2")).to_be_visible()
    await page.locator(".ant-drawer .ant-select-multiple").hover()
    await page.locator(".ant-drawer .ant-select-clear").click()
    await page.get_by_role("button", name="保存修改").click()
    await expect(point).to_be_hidden()
    with db.connect() as conn:
        assert not conn.exec_driver_sql("SELECT * FROM question_knowledge_points WHERE question_id=3").all()
    await create_question(page, "编辑后新建")
    await expect(rows).to_have_count(4)


async def create_question(page, title):
    await page.get_by_role("button", name="新建题目").click()
    await page.get_by_placeholder("请输入题干").fill(title)
    await page.locator(".ant-select").filter(has_text="请选择题型").click()
    await page.locator(".ant-select-item-option-content").get_by_text("填空").click()
    await page.get_by_placeholder("单选填字母", exact=False).fill("H2O")
    await page.locator(".ant-select").filter(has_text="请选择难度").click()
    await page.locator(".ant-select-item-option-content").get_by_text("2", exact=True).click()
    await page.get_by_role("button", name=re.compile(r"提\s*交")).click()


async def reject(route, status=401):
    await route.fulfill(status=status, json={"success": False, "data": None, "error": "拒绝访问"})


async def test_shared_refresh_and_single_write(page, db):
    # 两个首发请求都收到 401。刷新及重试交给真实后端。
    calls = []
    submitted = asyncio.Event()

    async def intercept(route):
        request = route.request
        action = "refresh" if request.url.endswith("/refresh") else request.method
        calls.append(action)
        if action == "GET" and calls.count("GET") == 1:
            await asyncio.wait_for(submitted.wait(), timeout=8)
            await reject(route)
        elif action == "POST" and calls.count("POST") == 1:
            submitted.set()
            await reject(route)
        else:
            await route.fallback()

    await page.route("**/api/questions", intercept)
    await page.route("**/api/auth/refresh", intercept)
    await page.goto("http://chemai.test/teacher/questions")
    await sign_in(page)
    await create_question(page, "只建一题")
    await expect(page.locator("tbody tr[data-row-key]").first).to_contain_text("只建一题")
    assert calls.count("refresh") == 1 and calls.count("POST") == 2
    with db.connect() as conn:
        assert len(conn.execute(questions.select()).all()) == 4


@pytest.mark.parametrize("case", ["disabled", "retry_401", "forbidden"])
async def test_bounded_recovery(page, db, case):
    await page.goto("http://chemai.test/teacher/questions")
    await sign_in(page)
    await expect(page.locator("tbody tr[data-row-key]")).to_have_count(3)
    calls = []

    async def intercept(route):
        if route.request.url.endswith("/refresh"):
            calls.append("refresh")
            await route.fallback()
        else:
            calls.append("list")
            if case == "disabled":
                await route.fallback()
            else:
                await reject(route, 403 if case == "forbidden" else 401)

    await page.route("**/api/questions", intercept)
    await page.route("**/api/auth/refresh", intercept)
    if case == "disabled":
        with db.begin() as conn:
            conn.execute(users.update().where(users.c.id == 1).values(is_active=False))
    await page.reload()
    if case == "forbidden":
        await expect(page.get_by_text("拒绝访问")).to_be_visible()
        await expect(page.get_by_text("王老师")).to_be_visible()
        assert calls == ["list"]
    else:
        await expect(page).to_have_url("http://chemai.test/login")
        assert calls == (["list", "refresh"] if case == "disabled" else ["list", "refresh", "list"])
        await page.reload()
        await expect(page.get_by_label("账号")).to_be_visible()


async def test_student_read_only(page):
    await page.goto("http://chemai.test/teacher/questions")
    await sign_in(page, "student01")
    await expect(page.get_by_text("李明")).to_be_visible()
    rows = page.locator("tbody tr[data-row-key]")
    await expect(rows).to_have_count(1)
    await expect(rows.first).to_contain_text("下列物质中属于电解质的是")
    await expect(page.get_by_role("button", name="新建题目")).to_have_count(0)
    await expect(page.get_by_role("button", name=re.compile(r"编\s*辑"))).to_have_count(0)
    await expect(page.get_by_text("审核状态")).to_have_count(0)
    await expect(page.get_by_label("筛选审核状态")).to_have_count(0)
    await expect(rows.get_by_role("button")).to_have_count(0)
    await page.get_by_placeholder("题干关键词").fill("配平")
    await button(page, "筛选").click()
    await expect(page.get_by_text("没有符合筛选条件的题目")).to_be_visible()


async def test_admin_saved_retry_only_list(page):
    await page.goto("http://chemai.test/login")
    await sign_in(page, "admin01")
    await expect(page.locator("tbody tr[data-row-key]")).to_have_count(3)
    calls = []

    async def fail_first_list(route):
        calls.append(route.request.method)
        if calls == ["POST", "GET"]:
            await reject(route, 500)
        else:
            await route.fallback()

    await page.route("**/api/questions", fail_first_list)
    await create_question(page, "管理员的新题")
    await expect(page.get_by_text("题目已保存，列表刷新失败")).to_be_visible()
    await page.get_by_role("button", name=re.compile(r"重\s*试")).click()
    await expect(page.locator("tbody tr[data-row-key]").first).to_contain_text("管理员的新题")
    assert calls == ["POST", "GET", "GET"]


def button(parent, text):
    return parent.get_by_role("button", name=re.compile("^" + r"\s*".join(text) + "$"))


async def choose_filter(page, placeholder, value):
    await page.locator(".ant-select").filter(has_text=placeholder).click()
    await page.locator(".ant-select-item-option-content:visible").get_by_text(value, exact=True).click()


async def test_question_filters_and_review(page):
    await page.goto("http://chemai.test/teacher/questions")
    await sign_in(page)
    rows = page.locator("tbody tr[data-row-key]")
    await expect(rows).to_have_count(3)
    await choose_filter(page, "全部难度", "难度 3")
    await choose_filter(page, "全部审核状态", "待复核")
    await page.get_by_placeholder("题干关键词").fill("氧化")
    async with page.expect_request("**/api/questions?*") as info:
        await button(page, "筛选").click()
    assert parse_qs(urlsplit((await info.value).url).query) == {
        "difficulty": ["3"], "review_status": ["pending"], "keyword": ["氧化"],
    }
    await expect(rows).to_have_count(1)
    await button(rows, "通过").click()
    await expect(page.get_by_text("没有符合筛选条件的题目")).to_be_visible()
    await button(page, "清除筛选").click()
    await expect(rows).to_have_count(3)
    draft = rows.filter(has_text="配平")
    await button(draft, "标待复核").click()
    await expect(draft.get_by_text("待复核", exact=True)).to_be_visible()
    await button(draft, "通过").click()
    await expect(rows.get_by_text("已通过", exact=True)).to_have_count(3)
    await expect(rows.get_by_role("button")).to_have_count(3)
    await expect(button(rows, "删除")).to_have_count(3)


async def test_latest_query_and_role_change(page, db):
    await page.goto("http://chemai.test/teacher/questions")
    await sign_in(page)
    rows = page.locator("tbody tr[data-row-key]")
    await expect(rows).to_have_count(3)
    started, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def delayed(route):
        started.set()
        await asyncio.wait_for(release.wait(), 8)
        await route.fulfill(json={"success": True, "data": [], "error": None})
        finished.set()

    await page.route("**/api/questions?*", delayed, times=1)
    keyword = page.get_by_placeholder("题干关键词")
    await keyword.fill("旧查询")
    await button(page, "筛选").click()
    await asyncio.wait_for(started.wait(), 8)
    await keyword.fill("配平")
    await choose_filter(page, "全部审核状态", "草稿")
    await button(page, "筛选").click()
    await expect(rows).to_have_count(1)
    release.set()
    await asyncio.wait_for(finished.wait(), 8)
    await expect(rows).to_contain_text("配平")
    with db.begin() as conn:
        conn.execute(users.update().where(users.c.id == 1).values(role="student", class_id=1))
    await button(page, "筛选").click()
    await expect(rows).to_contain_text("电解质")
    await expect(keyword).to_have_value("")
    await expect(rows.get_by_role("button")).to_have_count(0)
    await expect(page.get_by_label("筛选审核状态")).to_have_count(0)


async def test_delete_confirmation_and_usage(page, db):
    await page.goto("http://chemai.test/teacher/questions")
    await sign_in(page)
    rows = page.locator("tbody tr[data-row-key]")
    approved = rows.filter(has_text="电解质")
    deleted = []
    page.on("request", lambda r: deleted.append(r.url) if r.method == "DELETE" else None)
    confirm = button(page, "确认删除")

    await page.route("**/api/questions/1/usage", lambda route: reject(route, 500), times=1)
    await button(approved, "删除").click()
    await expect(page.get_by_text("拒绝访问")).to_be_visible()
    await expect(confirm).not_to_be_visible()
    await button(approved, "删除").click()
    await expect(page.get_by_text("这道题将被删除，且不能恢复。")).to_be_visible()
    await button(page, "取消").click()
    await expect(confirm).not_to_be_visible()
    assert not deleted

    await button(approved, "删除").click()
    await expect(confirm).to_be_visible()
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO papers (id,status) VALUES (1,'draft')")
        conn.exec_driver_sql("INSERT INTO paper_questions (paper_id,question_id,position) VALUES (1,1,1)")
    await confirm.click()
    notice = page.get_by_text("这道题已被 1 份卷子使用，不能删除")
    await expect(notice).to_be_visible()
    await expect(confirm).not_to_be_visible()
    async with page.expect_response("**/api/questions/1/usage"):
        await button(approved, "删除").click()
    await expect(notice).to_be_visible()
    await expect(confirm).not_to_be_visible()
    assert len(deleted) == 1
    await button(rows.filter(has_text="配平"), "删除").click()
    await confirm.click()
    await expect(rows).to_have_count(2)
    assert [urlsplit(url).path for url in deleted] == ["/api/questions/1", "/api/questions/2"]


@pytest.mark.parametrize("action", ["审核", "删除"])
async def test_action_retry_only_list(page, action):
    await page.goto("http://chemai.test/teacher/questions")
    await sign_in(page)
    rows = page.locator("tbody tr[data-row-key]")
    await expect(rows).to_have_count(3)
    calls = []
    page.on("request", lambda r: calls.append(r.method) if "/api/questions" in r.url else None)
    await page.route("**/api/questions", lambda route: reject(route, 500), times=1)
    draft = rows.filter(has_text="配平")
    if action == "审核":
        await button(draft, "通过").click()
    else:
        await button(draft, "删除").click()
        await button(page, "确认删除").click()
    await expect(page.get_by_text(f"题目已{action}，列表刷新失败")).to_be_visible()
    await button(page, "重试").click()
    if action == "审核":
        await expect(draft).to_contain_text("已通过")
        assert calls == ["POST", "GET", "GET"]
    else:
        await expect(rows).to_have_count(2)
        assert calls == ["GET", "DELETE", "GET", "GET"]
