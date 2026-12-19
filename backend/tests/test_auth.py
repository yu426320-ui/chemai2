import time
from types import SimpleNamespace

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.auth import (
    get_current_user, issue_token, read_token, require_class, require_owner, require_self, signing_key,
)
from app.database import classes, questions, users
from app.main import app, seed_demo

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("key", [None, "x" * 31])
async def test_secret_required(monkeypatch, key):
    if key is None:
        monkeypatch.delenv("CHEMAI_JWT_SECRET")
    else:
        monkeypatch.setenv("CHEMAI_JWT_SECRET", key)
    with pytest.raises(RuntimeError, match="CHEMAI_JWT_SECRET"):
        async with app.router.lifespan_context(app):
            pytest.fail("不应启动")


@pytest.mark.parametrize(("purpose", "seconds"), [("access", 900), ("refresh", 604800)])
def test_token_rules(purpose, seconds):
    token = issue_token(SimpleNamespace(id=1, auth_version=3), purpose)
    claims = jwt.decode(token, signing_key(), algorithms=["HS256"])
    assert abs(claims["exp"] - time.time() - seconds) < 2
    assert read_token(token, purpose) == (1, 3)
    invalid = [
        jwt.encode(claims, b"x" * 32),
        jwt.encode(claims | {"exp": 1}, signing_key()),
        jwt.encode(claims | {"auth_version": True}, signing_key()),
        jwt.encode(claims | {"token_type": "other"}, signing_key()),
    ]
    for key in ("sub", "exp", "token_type", "auth_version"):
        invalid.append(jwt.encode({k: v for k, v in claims.items() if k != key}, signing_key()))
    for value in invalid:
        with pytest.raises(HTTPException) as error:
            read_token(value, purpose)
        assert error.value.status_code == 401


def unauthorized(response):
    assert response.status_code == 401
    assert response.json() == {"success": False, "data": None, "error": "未授权"}


async def login(client, username="teacher01"):
    response = await client.post("/api/auth/login", json={"username": username, "password": "test-only"})
    assert response.status_code == 200
    body = response.json()
    assert body == {"success": True, "data": body["data"], "error": None}
    return body["data"]


async def test_login(client, db):
    seed_demo()
    for name, role in [("teacher01", "teacher"), ("admin01", "admin"), ("student01", "student")]:
        data = await login(client, name)
        with db.connect() as conn:
            user = conn.execute(users.select().where(users.c.username == name)).one()
        assert set(data) == {"access_token", "refresh_token", "user"}
        assert data["user"] == {"id": user.id, "name": user.name, "role": role}
        for purpose in ("access", "refresh"):
            assert read_token(data[purpose + "_token"], purpose) == (user.id, 0)
    with db.begin() as conn:
        conn.execute(users.update().where(users.c.id == 1).values(is_active=False))
    for name, password in [("unknown", "test-only"), ("admin01", "wrong"), ("teacher01", "test-only")]:
        unauthorized(await client.post("/api/auth/login", json={"username": name, "password": password}))


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def current(token):
    return get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))


async def test_refresh(client, db):
    seed_demo()
    pair = await login(client)
    refresh = pair["refresh_token"]
    original = jwt.decode(refresh, signing_key(), algorithms=["HS256"])
    with db.begin() as conn:
        conn.execute(users.update().where(users.c.id == 1).values(role="admin", name="新姓名"))
    assert current(pair["access_token"]).role == "admin"
    response = await client.post("/api/auth/refresh", headers=bearer(refresh))
    assert response.status_code == 200
    data = response.json()["data"]
    assert set(data) == {"user", "access_token"}
    assert data["user"] == {"id": 1, "name": "新姓名", "role": "admin"}
    assert current(data["access_token"]).id == 1
    assert data["access_token"] != pair["access_token"]
    assert jwt.decode(refresh, signing_key(), algorithms=["HS256"])["exp"] == original["exp"]
    with pytest.raises(HTTPException) as error:
        current(refresh)
    assert error.value.status_code == 401
    unauthorized(await client.post("/api/auth/refresh"))
    for bad in [pair["access_token"], jwt.encode(original | {"exp": 1}, signing_key()),
                jwt.encode(original, b"x" * 32)]:
        unauthorized(await client.post("/api/auth/refresh", headers=bearer(bad)))


async def test_revoke_all_logins(client, db):
    seed_demo()
    pairs = [await login(client), await login(client)]
    assert pairs[0] != pairs[1]
    other = await login(client, "admin01")
    for active in (0, 1):
        with db.begin() as conn:
            conn.exec_driver_sql("UPDATE users SET is_active=? WHERE id=1", (active,))
        for pair in pairs:
            unauthorized(await client.get("/api/questions", headers=bearer(pair["access_token"])))
            unauthorized(await client.post("/api/auth/refresh", headers=bearer(pair["refresh_token"])))
        assert (await client.get("/api/questions", headers=bearer(other["access_token"]))).status_code == 200
        assert (await client.post("/api/auth/refresh", headers=bearer(other["refresh_token"]))).status_code == 200
    new = await login(client)
    assert current(new["access_token"]).auth_version == 1
    assert (await client.get("/api/questions", headers=bearer(new["access_token"]))).status_code == 200
    assert (await client.post("/api/auth/refresh", headers=bearer(new["refresh_token"]))).status_code == 200


@pytest.fixture
def people(db):
    seed_demo()
    with db.begin() as conn:
        conn.execute(users.insert().values(
            username="teacher02", name="陈老师", role="teacher",
            password_hash=conn.scalar(users.select().with_only_columns(users.c.password_hash)),
        ))
        return {u.username: u for u in conn.execute(users.select())}


def test_denial_1_colleague_question(db, people):
    with db.begin() as conn:
        question = conn.execute(questions.select().limit(1)).one()
        for name in ["teacher02", "student01"]:
            with pytest.raises(HTTPException) as error:
                require_owner(people[name], question.created_by)
                conn.execute(questions.update().where(questions.c.id == question.id).values(content="修改"))
            assert error.value.status_code == 403
            if name == "teacher02":
                assert error.value.detail == "不是这道题的创建者"
            assert conn.execute(questions.select().where(questions.c.id == question.id)).one() == question
        for name in ["teacher01", "admin01"]:
            require_owner(people[name], question.created_by)


def test_denial_2_read_another_submission(people):
    submission = {"student_id": people["student02"].id, "content": "答卷内容"}
    result = None
    with pytest.raises(HTTPException) as error:
        require_self(people["student01"], submission["student_id"])
        result = submission["content"]
    assert error.value.status_code == 403
    assert result is None
    for name in ["student02", "admin01"]:
        require_self(people[name], submission["student_id"])


def test_denial_3_write_another_answer(people):
    answer = {"student_id": people["student02"].id, "value": "A"}
    with pytest.raises(HTTPException) as error:
        require_self(people["student01"], answer["student_id"])
        answer["value"] = "B"
    assert error.value.status_code == 403
    assert answer["value"] == "A"
    for name in ["student02", "admin01"]:
        require_self(people[name], answer["student_id"])


@pytest.fixture
def second_class(people, db):
    with db.begin() as conn:
        return conn.scalar(classes.insert().values(
            name="二班", teacher_id=people["teacher02"].id,
        ).returning(classes.c.id))


def test_denial_4_other_class(people, second_class, db):
    teacher = people["teacher01"]
    require_class(teacher, people["student01"].class_id)
    with pytest.raises(HTTPException) as error:
        require_class(teacher, second_class)
    assert error.value.status_code == 403
    require_class(people["admin01"], second_class)
    with db.begin() as conn:
        conn.execute(classes.update().where(classes.c.id == second_class).values(teacher_id=teacher.id))
    require_class(teacher, second_class)
    with pytest.raises(HTTPException) as error:
        require_class(people["teacher02"], second_class)
    assert error.value.status_code == 403


def forbidden(response):
    assert response.status_code == 403
    body = response.json()
    assert body == {"success": False, "data": None, "error": body["error"]}
    assert isinstance(body["error"], str) and body["error"].strip()


async def test_class_list(client, db, people, second_class):
    async def headers(name):
        return bearer((await login(client, name))["access_token"])

    url = "/api/classes"
    teacher = await headers("teacher01")
    response = await client.get(url, headers=teacher)
    assert response.status_code == 200
    first = {"id": 1, "name": "高一（1）班", "teacher_id": 1}
    assert response.json() == {"success": True, "data": [first], "error": None}
    admin = await client.get(url, headers=await headers("admin01"))
    assert admin.status_code == 200
    assert sorted(admin.json()["data"], key=lambda row: row["id"]) == [
        first, {"id": second_class, "name": "二班", "teacher_id": people["teacher02"].id},
    ]
    forbidden(await client.get(url, headers=await headers("student01")))
    with db.begin() as conn:
        conn.execute(classes.update().values(teacher_id=people["teacher02"].id))
    empty = await client.get(url, headers=teacher)
    assert empty.status_code == 200 and empty.json()["data"] == []


QUESTION = {"content": "题干", "options": [], "answer": "水", "type": "blank", "difficulty": 1}


async def test_edit_question_permissions(client, people):
    async def headers(name):
        return bearer((await login(client, name))["access_token"])

    teacher = await headers("teacher01")
    student = await headers("student01")
    colleague = await headers("teacher02")
    admin = await headers("admin01")
    url = "/api/questions"
    before = (await client.get(url, headers=teacher)).json()["data"]
    by_status = {row["review_status"]: row for row in before}
    draft = by_status["draft"]
    path = f"{url}/{draft['id']}"
    approved = f"{url}/{by_status['approved']['id']}"
    unauthorized(await client.patch(path, json={"content": "未登录"}))
    for target in [path, approved]:
        forbidden(await client.patch(target, headers=student, json={"content": "越权"}))
        forbidden(await client.put(target, headers=student, json=QUESTION))
    denied = await client.patch(path, headers=colleague, json={"content": "越权"})
    forbidden(denied)
    assert denied.json()["error"] == "不是这道题的创建者"
    for actor in [teacher, admin]:
        assert (await client.put(approved, headers=actor, json=QUESTION)).status_code == 409
    assert (await client.patch(url + "/999", headers=teacher, json=QUESTION)).status_code == 404
    for invalid in [{}, {"created_by": 2}, {"review_status": "approved"}, {"type": "single"}]:
        response = await client.patch(path, headers=teacher, json=invalid)
        assert response.status_code == 422
        assert response.json() == {"success": False, "data": None, "error": response.json()["error"]}
    assert (await client.get(url, headers=teacher)).json()["data"] == before

    changed = await client.patch(path, headers=teacher, json={"content": "新题干"})
    assert changed.status_code == 200
    assert changed.json() == {"success": True, "data": draft | {"content": "新题干"}, "error": None}
    replaced = await client.put(path, headers=admin, json=QUESTION)
    assert replaced.status_code == 200
    expected = draft | QUESTION | {"analysis": ""}
    assert replaced.json()["data"] == expected
    assert expected in (await client.get(url, headers=teacher)).json()["data"]


async def test_denial_5_anonymous(client):
    assert (await client.get("/api/health")).status_code == 200
    unauthorized(await client.get("/api/questions"))
    unauthorized(await client.post("/api/questions", json=QUESTION))


async def test_denial_6_forged(client):
    seed_demo()
    token = (await login(client))["access_token"]
    payload, signature = token.rsplit(".", 1)
    changed = ("B" if signature[0] == "A" else "A") + signature[1:]
    unauthorized(await client.get("/api/questions", headers=bearer(payload + "." + changed)))


async def test_expired_and_wrong_purpose(client):
    seed_demo()
    pair = await login(client)
    claims = jwt.decode(pair["access_token"], signing_key(), algorithms=["HS256"])
    expired = jwt.encode(claims | {"exp": 1}, signing_key())
    for token in [expired, pair["refresh_token"]]:
        unauthorized(await client.get("/api/questions", headers=bearer(token)))
    refreshed = await client.post("/api/auth/refresh", headers=bearer(pair["refresh_token"]))
    header = bearer(refreshed.json()["data"]["access_token"])
    assert (await client.get("/api/questions", headers=header)).status_code == 200


async def test_question_visibility(client, people, db):
    async def listing(name):
        header = bearer((await login(client, name))["access_token"])
        response = await client.get("/api/questions", headers=header)
        assert response.status_code == 200
        return response.json()["data"]

    assert await listing("teacher02") == []
    with db.begin() as conn:
        for status in ["approved", "pending", "draft"]:
            conn.execute(questions.insert().values(
                **QUESTION, created_by=people["teacher02"].id, review_status=status,
            ))
    for name in ["teacher01", "teacher02"]:
        rows = await listing(name)
        assert len(rows) == 3
        assert {q["created_by"] for q in rows} == {people[name].id}
        assert {q["review_status"] for q in rows} == {"approved", "pending", "draft"}
    all_rows = await listing("admin01")
    assert len(all_rows) == 6
    safe_fields = ["id", "content", "type", "options", "difficulty"]
    assert await listing("student01") == [
        {key: q[key] for key in safe_fields} for q in all_rows if q["review_status"] == "approved"
    ]


async def test_creation_identity_and_denials(client, people, db):
    for name in ["teacher02", "admin01"]:
        headers = bearer((await login(client, name))["access_token"])
        response = await client.post("/api/questions", headers=headers, json=QUESTION)
        assert response.status_code == 201
        created = response.json()["data"]
        assert created["created_by"] == people[name].id and created["review_status"] == "draft"
        assert created in (await client.get("/api/questions", headers=headers)).json()["data"]

    with db.connect() as conn:
        before = conn.execute(questions.select()).all()
    student = bearer((await login(client, "student01"))["access_token"])
    forbidden(await client.post("/api/questions", headers=student, json=QUESTION))
    teacher = bearer((await login(client))["access_token"])
    spoof = await client.post("/api/questions", headers=teacher, json=QUESTION | {"created_by": 2})
    assert spoof.status_code == 422 and spoof.json()["data"] is None
    with db.connect() as conn:
        assert conn.execute(questions.select()).all() == before


async def test_filtered_visibility(client, people, db):
    with db.begin() as conn:
        for name in ("teacher01", "teacher02"):
            for status in ("approved", "draft", "pending"):
                conn.execute(questions.insert().values(**(QUESTION | dict(
                    created_by=people[name].id, content="同题", answer="A", analysis="隐藏解析",
                    review_status=status, difficulty=2,
                ))))

    async def listing(name, keyword="同题", **params):
        response = await client.get("/api/questions", headers=bearer(issue_token(people[name], "access")),
                                    params=dict(keyword=keyword, difficulty=2, **params))
        assert response.status_code == 200
        return response.json()["data"]

    for name in ("teacher01", "teacher02"):
        rows = await listing(name, review_status="pending")
        assert len(rows) == 1 and rows[0]["created_by"] == people[name].id
    assert len(await listing("admin01", review_status="pending")) == 2
    for status in ("draft", "pending"):
        assert await listing("student01", review_status=status) == []
    for keyword in ("隐藏解析", "A", "配平"):
        assert await listing("student01", keyword) == []
    rows = await listing("student01")
    assert len(rows) == 2 and rows == await listing("student01", review_status="approved")
    assert all(set(q) == {"id", "content", "type", "options", "difficulty"} for q in rows)


async def test_management_permissions(client, people):
    admin = bearer(issue_token(people["admin01"], "access"))
    teacher = bearer(issue_token(people["teacher01"], "access"))
    url = "/api/questions"
    rows = (await client.get(url, headers=teacher)).json()["data"]
    draft = next(q for q in rows if q["review_status"] == "draft")
    path = f"{url}/{draft['id']}"
    for method, suffix, body in [
        ("POST", "/review", {"review_status": "approved"}),
        ("GET", "/usage", None), ("DELETE", "", None),
    ]:
        for name, code in [(None, 401), ("student01", 403), ("teacher02", 403), ("admin01", 404)]:
            headers = bearer(issue_token(people[name], "access")) if name else {}
            target = url + "/999" if code == 404 else path
            response = await client.request(method, target + suffix, headers=headers, json=body)
            assert response.status_code == code
            error = response.json()["error"]
            assert isinstance(error, str) and error
            assert response.json() == {"success": False, "data": None, "error": error}
    assert (await client.get(url, headers=teacher)).json()["data"] == rows
    for method, suffix, expected in [
        ("POST", "/review", draft | {"review_status": "approved"}),
        ("GET", "/usage", {"paper_count": 0}),
        ("DELETE", "", {"id": draft["id"]}),
    ]:
        body = {"review_status": "approved"} if method == "POST" else None
        response = await client.request(method, path + suffix, headers=admin, json=body)
        assert response.status_code == 200
        assert response.json() == {"success": True, "data": expected, "error": None}


async def test_question_lifecycle(client, people, db, monkeypatch):
    teacher = bearer(issue_token(people["teacher01"], "access"))
    admin = bearer(issue_token(people["admin01"], "access"))
    student = bearer(issue_token(people["student01"], "access"))
    url = "/api/questions"

    async def search():
        return (await client.get(url, params={"keyword": "氯化钠"}, headers=student)).json()["data"]

    created = (await client.post(url, headers=teacher, json=QUESTION)).json()["data"]
    path = f"{url}/{created['id']}"
    edited = await client.patch(path, headers=teacher, json={"content": "氯化钠的化学式", "answer": "NaCl"})
    assert edited.status_code == 200
    assert (await client.post(path + "/review", headers=teacher, json={"review_status": "pending"})).status_code == 200
    assert await search() == []
    for code in (200, 409):
        response = await client.post(path + "/review", headers=admin, json={"review_status": "approved"})
        assert response.status_code == code
    assert (await client.put(path, headers=admin, json=QUESTION)).status_code == 409
    expected = [{k: edited.json()["data"][k] for k in ("id", "type", "content", "difficulty", "options")}]
    assert await search() == expected
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO papers (id,status) VALUES (1,'draft')")
        conn.exec_driver_sql("INSERT INTO paper_questions (paper_id,question_id,position) VALUES (1,?,1)", (created["id"],))
    assert (await client.delete(path, headers=admin)).status_code == 409
    unused = (await client.post(url, headers=teacher, json=QUESTION)).json()["data"]
    removed = f"{url}/{unused['id']}"
    assert (await client.delete(removed, headers=teacher)).status_code == 200

    monkeypatch.delenv("CHEMAI_SEED_DEMO")
    db.dispose()
    async with app.router.lifespan_context(app):
        assert await search() == expected
        assert (await client.get(path + "/usage", headers=teacher)).json()["data"] == {"paper_count": 1}
        assert (await client.get(removed + "/usage", headers=teacher)).status_code == 404
