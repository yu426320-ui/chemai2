import asyncio
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier

import pytest
from sqlalchemy import select, update

from app.auth import issue_token
from app.database import ROOT, classes, questions, users
from app.main import app

pytestmark = pytest.mark.anyio

SINGLE = {
    "content": "水的化学式是？", "type": "single", "options": ["H2O", "CO2"],
    "answer": "A", "analysis": "水分子含两个氢原子。", "difficulty": 1,
}
MULTIPLE = dict(SINGLE, type="multiple", options=["H2O", "CO2", "水"], answer="C,A")
BLANK = dict(SINGLE, type="blank", options=[], answer=" H2O ")


@pytest.fixture
async def teacher_client(client, db):
    with db.begin() as conn:
        teacher = conn.execute(users.insert().values(
            id=1, username="teacher01", name="王老师", role="teacher", password_hash="unused",
        ).returning(users)).one()
    client.headers["Authorization"] = "Bearer " + issue_token(teacher, "access")
    return client


def data(response, status=200):
    assert response.status_code == status, response.text
    body = response.json()
    assert body == {"success": True, "data": body["data"], "error": None}
    return body["data"]


def check_error(response, status):
    assert response.status_code == status
    body = response.json()
    assert body == {"success": False, "data": None, "error": body["error"]}
    assert isinstance(body["error"], str) and body["error"].strip()


async def authorize(client):
    response = await client.post("/api/auth/login", json={"username": "teacher01", "password": "test-only"})
    client.headers["Authorization"] = "Bearer " + data(response)["access_token"]


async def test_health_and_empty_list(client, db):
    async with app.router.lifespan_context(app):
        assert data(await client.get("/api/health")) == {"status": "ok"}
        with db.begin() as conn:
            conn.execute(questions.delete())
        await authorize(client)
        assert data(await client.get("/api/questions")) == []


async def test_simultaneous_startups_seed_once(client, db):
    ready = Barrier(2)

    async def start():
        ready.wait(timeout=5)
        async with app.router.lifespan_context(app):
            pass

    with ThreadPoolExecutor(max_workers=2) as workers:
        tasks = [workers.submit(asyncio.run, start()) for _ in range(2)]
        for task in tasks:
            task.result()
    with db.connect() as conn:
        assert len(conn.execute(select(users)).all()) == 4
        assert len(conn.execute(select(classes)).all()) == 1
    await authorize(client)
    assert len(data(await client.get("/api/questions"))) == 3


async def test_seed_and_restart(client, db):
    for _ in range(3):
        async with app.router.lifespan_context(app):
            await authorize(client)
            rows = data(await client.get("/api/questions"))
            assert [(q["content"], q["type"], q["options"], q["answer"],
                     q["difficulty"], q["review_status"]) for q in rows] == [
                ("关于氧化还原反应，下列说法正确的是", "multiple",
                 ["氧化剂得电子", "还原剂失电子", "化合价不变"], "AB", 3, "pending"),
                ("配平：Fe + O2 → Fe3O4", "blank", [], "3Fe + 2O2 → Fe3O4", 2, "draft"),
                ("下列物质中属于电解质的是", "single", ["NaCl", "蔗糖", "CO2"], "A", 2, "approved"),
            ]
            assert all(q["analysis"] == "" and q["created_by"] == 1 for q in rows)
    new = data(await client.post("/api/questions", json=SINGLE), 201)
    for _ in range(2):
        db.dispose()
        async with app.router.lifespan_context(app):
            assert data(await client.get("/api/questions")) == [new, *rows]


@pytest.mark.parametrize(("payload", "answer"), [
    (SINGLE, "A"), (MULTIPLE, "AC"), (dict(MULTIPLE, answer="ac"), "AC"), (BLANK, " H2O "),
])
async def test_create_and_no_reseed(teacher_client, payload, answer):
    client = teacher_client
    created = data(await client.post("/api/questions", json=payload), 201)
    assert created == {
        **payload, "answer": answer, "id": 1, "review_status": "draft",
        "created_by": 1, "created_at": created["created_at"],
    }
    datetime.fromisoformat(created["created_at"])
    async with app.router.lifespan_context(app):
        assert data(await client.get("/api/questions")) == [created]


async def test_duplicate_order_and_database_change(teacher_client, db):
    client = teacher_client
    payload = SINGLE.copy()
    del payload["analysis"]
    for _ in range(3):
        assert data(await client.post("/api/questions", json=payload), 201)["analysis"] == ""
    with db.begin() as conn:
        conn.execute(update(questions).values(created_at=datetime(2026, 1, 1)))
        conn.execute(update(questions).where(questions.c.id == 1).values(
            content="题干已修改", created_at=datetime(2026, 2, 1),
        ))
    rows = data(await client.get("/api/questions"))
    assert [q["id"] for q in rows] == [1, 3, 2]
    assert rows[0]["content"] == "题干已修改"


@pytest.mark.parametrize("invalid", [
    {"content": " \t"}, {"type": "other"}, {"options": ["a"]}, {"options": ["a", " "]},
    {"options": "AB"}, {"options": ["a", 1]}, {"answer": "C"}, {"answer": "AB"},
    {"type": "multiple"}, {"type": "multiple", "answer": "Aa"},
    {"type": "multiple", "answer": "AC"}, {"type": "multiple", "answer": "A,B!"},
    {"type": "blank"}, {"type": "blank", "options": [], "answer": "   "},
    {"difficulty": 0}, {"difficulty": 4}, {"difficulty": "1"}, {"difficulty": True},
    {"analysis": 1}, {"review_status": "approved"}, {"created_by": 2},
])
async def test_reject_invalid_input(teacher_client, invalid):
    client = teacher_client
    check_error(await client.post("/api/questions", json=SINGLE | invalid), 422)
    assert data(await client.get("/api/questions")) == []


async def test_error_responses(teacher_client, db):
    client = teacher_client
    check_error(await client.post("/api/questions", content="{"), 422)
    check_error(await client.get("/api/missing"), 404)
    check_error(await client.delete("/api/questions"), 405)
    questions.drop(db)
    check_error(await client.get("/api/questions"), 500)


@pytest.mark.parametrize("cwd", [ROOT, ROOT / "backend"])
def test_database_path(cwd):
    # 仅解析路径，不打开开发库连接。
    result = subprocess.check_output([
        sys.executable, "-c",
        f"import sys; sys.path.insert(0, {str(ROOT / 'backend')!r}); "
        "from app.database import engine; print(engine.url.database)",
    ], cwd=cwd, text=True)
    assert result.strip() == str(ROOT / "chemai.db")
