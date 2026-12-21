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
        **payload, "knowledge_point_ids": [], "answer": answer, "id": 1, "review_status": "draft",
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


async def test_filters(teacher_client, db):
    with db.begin() as conn:
        for title, level, status in [
            ("NaCl 1%_溶液", 2, "pending"), ("NaCl", 3, "pending"),
            ("NaCl", 2, "draft"), ("NaOH", 2, "pending"),
        ]:
            conn.execute(questions.insert().values(
                **(SINGLE | dict(content=title, difficulty=level, review_status=status,
                                 created_at=datetime(2026, 1, 1), created_by=1)),
            ))

    async def ids(**params):
        return [q["id"] for q in data(await teacher_client.get("/api/questions", params=params))]

    assert await ids() == await ids(keyword="  ") == [4, 3, 2, 1]
    assert await ids(difficulty=2) == [4, 3, 1]
    assert await ids(review_status="pending") == [4, 2, 1]
    assert await ids(keyword="  NaCl ") == [3, 2, 1]
    assert await ids(keyword="nacl") == []
    assert await ids(keyword="%") == await ids(keyword="_") == [1]
    assert await ids(keyword="NaCl", difficulty=2, review_status="pending") == [1]
    for query in ["difficulty=0", "difficulty=4", "difficulty=1.5", "review_status=invalid"]:
        check_error(await teacher_client.get("/api/questions?" + query), 422)


@pytest.mark.parametrize("status", ["draft", "pending"])
async def test_edit_preserves_status(teacher_client, db, status):
    url = "/api/questions"
    forged = SINGLE | {"review_status": "approved"}
    check_error(await teacher_client.post(url, json=forged), 422)
    row = data(await teacher_client.post(url, json=SINGLE), 201)
    with db.begin() as conn:
        conn.execute(questions.update().values(review_status=status))
    path = f"{url}/{row['id']}"
    for method in ("PUT", "PATCH"):
        check_error(await teacher_client.request(method, path, json=forged), 422)
        values = (SINGLE if method == "PUT" else {}) | {"content": method}
        result = data(await teacher_client.request(method, path, json=values))
        assert result == row | {"content": method, "review_status": status}


STATUSES = ("draft", "pending", "approved")


@pytest.mark.parametrize("source", STATUSES)
@pytest.mark.parametrize("target", STATUSES)
async def test_review_transitions(teacher_client, db, source, target):
    url = "/api/questions"
    row = data(await teacher_client.post(url, json=SINGLE), 201)
    with db.begin() as conn:
        conn.execute(questions.update().values(review_status=source))
    response = await teacher_client.post(f"{url}/{row['id']}/review", json={"review_status": target})
    expected = row | {"review_status": source}
    if (source, target) in {("draft", "pending"), ("draft", "approved"), ("pending", "approved")}:
        expected["review_status"] = target
        assert data(response) == expected
    else:
        check_error(response, 409)
    assert data(await teacher_client.get(url)) == [expected]


async def test_invalid_review(teacher_client):
    row = data(await teacher_client.post("/api/questions", json=SINGLE), 201)
    for body in [{}, {"review_status": "unknown"}, {"review_status": "approved", "id": 1}]:
        check_error(await teacher_client.post(f"/api/questions/{row['id']}/review", json=body), 422)
    assert data(await teacher_client.get("/api/questions")) == [row]


@pytest.mark.parametrize("first", ["draft", "published"])
async def test_usage_and_delete_conflicts(teacher_client, db, first):
    url = "/api/questions"
    row = data(await teacher_client.post(url, json=SINGLE), 201)
    path = f"{url}/{row['id']}"
    with db.begin() as conn:
        conn.execute(questions.update().values(review_status="approved"))
    assert data(await teacher_client.get(path + "/usage")) == {"paper_count": 0}
    for count, status in enumerate([first, "published" if first == "draft" else "draft"], 1):
        with db.begin() as conn:
            conn.exec_driver_sql("INSERT INTO papers (id,status) VALUES (?,?)", (count, status))
            conn.exec_driver_sql("INSERT INTO paper_questions (paper_id,question_id,position) VALUES (?,?,1)", (count, row["id"]))
        denied = await teacher_client.delete(path)
        check_error(denied, 409)
        assert f"{count} 份" in denied.json()["error"]
        assert data(await teacher_client.get(path + "/usage")) == {"paper_count": count}
        assert data(await teacher_client.get(url)) == [row | {"review_status": "approved"}]


@pytest.mark.parametrize("status", STATUSES)
async def test_delete_unused(teacher_client, db, status):
    row = data(await teacher_client.post("/api/questions", json=SINGLE), 201)
    with db.begin() as conn:
        conn.execute(questions.update().values(review_status=status))
    path = f"/api/questions/{row['id']}"
    assert data(await teacher_client.delete(path)) == {"id": row["id"]}
    check_error(await teacher_client.delete(path), 404)
    assert data(await teacher_client.get("/api/questions")) == []
