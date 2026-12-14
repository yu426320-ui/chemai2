import asyncio
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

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
                request.method, url.path, content=request.post_data_buffer,
                headers={key: value for key, value in request.headers.items()
                         if key in ("content-type", "authorization")},
            )
            await route.fulfill(
                status=response.status_code, json=response.json(),
                headers={k: v for k, v in response.headers.items() if k == "x-chemai-user"},
            )
        else:
            name = "index.html" if url.path in ("/", "/about", "/teacher/questions", "/login") else url.path.lstrip("/")
            await route.fulfill(path=assets / name)

    async with app.router.lifespan_context(app), async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel="msedge")
        page = await browser.new_page()
        page.set_default_timeout(8000)
        await page.route("**/*", serve)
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


async def test_teacher_edits_question(page):
    await page.goto("http://chemai.test/teacher/questions")
    await sign_in(page)
    rows = page.locator("tbody tr[data-row-key]")
    edit = re.compile(r"编\s*辑")
    await expect(rows).to_have_count(3)
    await expect(rows.filter(has_text="已通过").get_by_role("button", name=edit)).to_have_count(0)
    await expect(rows.filter(has_text="草稿").get_by_role("button", name=edit)).to_be_visible()
    pending = rows.filter(has_text="待复核")
    await pending.get_by_role("button", name=edit).click()
    content = page.get_by_placeholder("请输入题干")
    await expect(content).to_have_value("关于氧化还原反应，下列说法正确的是")
    await expect(page.get_by_placeholder("请输入选项内容")).to_have_count(3)
    await expect(page.get_by_placeholder("单选填字母", exact=False)).to_have_value("AB")
    await content.fill("修改后的多选题")
    await page.get_by_role("button", name="保存修改").click()
    await expect(pending).to_contain_text("修改后的多选题")
    await page.reload()
    await expect(rows).to_have_count(3)
    await expect(pending).to_contain_text("修改后的多选题")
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
