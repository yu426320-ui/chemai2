import asyncio
from threading import Barrier

import pytest
import sqlalchemy as sa
from fastapi import HTTPException

from app.auth import issue_token
from app.database import attempts, attempt_answers, classes, papers, questions, users
from app.exams import transition
from app.main import app, seed_demo

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("status,actions,targets", [
    ("draft", "add remove publish", ["draft", "draft", "published"]),
    ("published", "add remove publish", [None, None, "published"]),
    ("pending", "start submit grade", ["in_progress", None, None]),
    ("in_progress", "start submit grade", ["in_progress", "submitted", None]),
    ("submitted", "start submit grade", [None, None, "graded"]),
    ("graded", "start submit grade", [None, None, None]),
])
def test_matrix(status, actions, targets):
    for action, target in zip(actions.split(), targets, strict=True):
        if target:
            assert transition(status, action) == target
        else:
            with pytest.raises(HTTPException) as exc:
                transition(status, action)
            assert exc.value.status_code == 400 and exc.value.detail
    assert all("/grade" not in path for path in app.openapi()["paths"])


@pytest.fixture
def api(db, client):
    seed_demo()
    with db.begin() as conn:
        conn.execute(users.insert().values(username="other", name="其他老师", role="teacher", password_hash="x"))
        tokens = {row.username: issue_token(row, "access") for row in conn.execute(sa.select(users))}

    async def request(path, body=None, *, who="teacher01", status=200, method=None):
        response = await client.request(
            method or ("GET" if body is None else "POST"), "/api" + path,
            headers={"Authorization": "Bearer " + tokens[who]} if who else {}, json=body,
        )
        result = response.json()
        if isinstance(status, tuple):
            assert response.status_code in status, (path, result)
        else:
            assert response.status_code == status, (path, result)
        assert set(result) == {"success", "data", "error"}
        if response.status_code >= 400:
            assert result["success"] is False and result["data"] is None
            assert isinstance(result["error"], str) and result["error"]
        else:
            assert result["success"] is True and result["error"] is None
        return result["data"]

    return request


async def test_paper_access(api, db):
    assert await api("/papers") == []
    await api("/papers", who=None, status=401)
    await api("/papers", {"name": "x"}, who="student01", status=403)
    for invalid in [{"name": "  "}, {"name": "x", "created_by": 1}, {"name": "x", "status": "published"}]:
        await api("/papers", invalid, status=422)
    paper = await api("/papers", {"name": " 周测 "}, status=201)
    assert paper == dict(id=1, name="周测", status="draft", created_by=1)
    await api("/papers/1", {"name": "改名"}, method="PATCH", status=405)
    assert await api("/papers/1") == paper | {"questions": []}
    assert await api("/papers", who="other") == []
    await api("/papers/1", who="other", status=403)
    await api("/papers/1", who="student01", status=403)
    with db.begin() as conn:
        conn.execute(papers.insert().values(status="draft"))
    assert await api("/papers", who="admin01") == [paper | {"question_count": 0}]
    await api("/papers/2", who="admin01", status=404)
    await api("/papers/2/questions", {"question_id": 1}, who="admin01", status=404)


async def test_order_and_lock(api, db):
    await api("/papers", {"name": "周测"}, status=201)
    path = "/papers/1/questions"
    for qid in (2, 3):
        await api(path, {"question_id": qid}, status=400)
    await api(path, {"question_id": 99}, status=404)
    with db.begin() as conn:
        conn.execute(questions.update().where(questions.c.id == 2).values(created_by=5, review_status="approved"))
    await api(path, {"question_id": 2}, status=403)
    await api(path, {"question_id": 1}, who="other", status=403)
    await api(path, {"question_id": 1})
    await api(path, {"question_id": 2}, who="admin01")
    same = await api(path, {"question_id": 1})
    assert same["changed"] is False and [q["id"] for q in same["questions"]] == [1, 2]
    await api(path + "/1", method="DELETE")
    result = await api(path, {"question_id": 1})
    assert result["questions"] == (await api("/papers/1"))["questions"]
    assert [(q["id"], q["position"]) for q in result["questions"]] == [(2, 1), (1, 2)]
    assert all(set(q) == {"id", "position", "type", "options", "content"} for q in result["questions"])
    with db.begin() as conn:
        conn.execute(papers.update().values(status="published"))
    for who in ("admin01", "teacher01"):
        await api(path, {"question_id": 1}, who=who, status=400)
        await api(path + "/1", method="DELETE", who=who, status=400)
    assert await api("/questions/1/usage") == {"paper_count": 1}
    await api("/questions/1", method="DELETE", status=409)


PUBLISH = "/papers/1/publish"
ITEMS = "/papers/1/questions"


async def prepare_paper(api, ids=(1,)):
    await api("/papers", {"name": "周测"}, status=201)
    for number in ids:
        await api(ITEMS, {"question_id": number})


@pytest.mark.parametrize("action", ["remove", "publish", "republish"])
async def test_admin_added_question_does_not_grant_ownership(api, db, action):
    await prepare_paper(api)
    question = await api("/questions", {
        "content": "水的化学式", "type": "blank", "options": [], "answer": "H2O", "difficulty": 1,
    }, who="other", status=201)
    qid = question["id"]
    await api(f"/questions/{qid}/review", {"review_status": "approved"}, who="other")
    await api(ITEMS, {"question_id": qid}, who="admin01")
    target = {"class_id": 1}
    if action == "republish":
        await api(PUBLISH, target, who="admin01")
        with db.begin() as conn:
            conn.execute(users.insert().values(
                username="new", name="新生", role="student", class_id=1, password_hash="x",
            ))

    paper = await api("/papers/1")
    before = snapshot(db)
    if action == "remove":
        await api(f"{ITEMS}/{qid}", method="DELETE", status=403)
    else:
        await api(PUBLISH, target, status=403)
    assert await api("/papers/1") == paper
    assert snapshot(db) == before

    if action == "remove":
        assert (await api(f"{ITEMS}/{qid}", method="DELETE", who="admin01"))["changed"]
        assert (await api(PUBLISH, target))["added"] == 2
    else:
        result = await api(PUBLISH, target, who="admin01")
        assert result["added"] == (1 if action == "republish" else 2)
        await api(f"{ITEMS}/{qid}", method="DELETE", status=403)


async def test_first_publish(api, db):
    await prepare_paper(api, ())
    await api(PUBLISH, {"class_id": 1}, status=400)
    await api(ITEMS, {"question_id": 1})
    with db.begin() as conn:
        conn.execute(classes.insert().values(name="二班", teacher_id=1))
        conn.execute(classes.insert().values(name="三班", teacher_id=5))
    assert await api("/classes/1/student-count") == {"count": 2}
    await api("/classes/3/student-count", status=403)
    await api(PUBLISH, {"class_id": 3}, status=403)
    await api(PUBLISH, {"class_id": 2}, status=400)
    await api(PUBLISH, {"class_id": 1}, who="other", status=403)
    with db.begin() as conn:
        conn.exec_driver_sql("""
            CREATE TRIGGER stop_batch BEFORE INSERT ON attempts WHEN (SELECT count(*) FROM attempts) = 1
            BEGIN SELECT RAISE(ABORT, 'fail'); END
        """)
    await api(PUBLISH, {"class_id": 1}, status=500)
    assert (await api("/papers/1"))["status"] == "draft"
    with db.begin() as conn:
        assert conn.execute(sa.select(attempts)).all() == []
        conn.exec_driver_sql("DROP TRIGGER stop_batch")
    assert await api(PUBLISH, {"class_id": 1}) == dict(status="published", class_id=1, added=2, skipped=0)
    assert (await api("/papers/1"))["status"] == "published"
    with db.connect() as conn:
        rows = conn.execute(sa.select(attempts)).all()
        assert {r.student_id for r in rows} == {3, 4}
        assert all(r.status == "pending" and r.class_id == 1 and r.published_at for r in rows)


async def race(db, first, second):
    # 两个请求都拿到独立连接后，再同时争抢写锁。
    barrier = Barrier(2, timeout=5)
    connections = set()

    def sync(conn, cursor, statement, *args):
        if statement == "BEGIN IMMEDIATE" and len(connections) < 2:
            connections.add(conn.connection.driver_connection)
            barrier.wait()

    sa.event.listen(db, "before_cursor_execute", sync)
    try:
        results = await asyncio.gather(first, second)
        assert len(connections) == 2
        return results
    finally:
        sa.event.remove(db, "before_cursor_execute", sync)


async def test_republish(api, db):
    await prepare_paper(api)
    batches = await race(db, api(PUBLISH, {"class_id": 1}), api(PUBLISH, {"class_id": 1}))
    assert sorted((r["added"], r["skipped"]) for r in batches) == [(0, 2), (2, 0)]
    with db.begin() as conn:
        original = conn.execute(sa.select(attempts).order_by(attempts.c.id)).all()
        conn.execute(classes.insert().values(name="二班", teacher_id=1))
        conn.execute(users.update().where(users.c.id == 3).values(class_id=2))
        for n in [1, 2]:
            conn.execute(users.insert().values(
                username=f"new{n}", name="新生", role="student", password_hash="x", class_id=n,
            ))
        assert len(original) == 2
    for n in [2, 1]:
        batch = await api(PUBLISH, {"class_id": n}, who="admin01" if n == 2 else "teacher01")
        assert (batch["added"], batch["skipped"]) == (1, 1)
    with db.connect() as conn:
        rows = conn.execute(sa.select(attempts).order_by(attempts.c.id)).all()
        assert rows[:2] == original
        assert [r.published_by for r in rows] == [1, 1, 2, 1]
        assert [(r.student_id, r.class_id) for r in rows[2:]] == [(7, 2), (6, 1)]


@pytest.mark.parametrize("remove", [True, False])
async def test_publish_and_edit_race(api, db, remove):
    await prepare_paper(api)
    await api("/questions/2/review", {"review_status": "approved"})
    edit = (api(ITEMS + "/1", method="DELETE", status=(200, 400)) if remove else
            api(ITEMS, {"question_id": 2}, status=(200, 400)))
    published, changed = await race(db, api(PUBLISH, {"class_id": 1}, status=(200, 400)), edit)
    paper = await api("/papers/1")
    assert [q["id"] for q in paper["questions"]] == ([1] if not changed else ([] if remove else [1, 2]))
    if changed and remove:
        assert published is None and paper["status"] == "draft"
    else:
        assert published["added"] == 2 and paper["status"] == "published"
    with db.connect() as conn:
        assert len(conn.execute(sa.select(attempts)).all()) == (2 if published else 0)


async def distribute(api):
    for n in [2, 3]:
        await api(f"/questions/{n}/review", {"review_status": "approved"})
    await prepare_paper(api, (3, 1, 2))
    await api(PUBLISH, {"class_id": 1})
    [record] = await api("/attempts", who="student01")
    return f"/attempts/{record['id']}"


async def test_start(api):
    assert await api("/attempts", who="student01") == []
    path = await distribute(api)
    await api("/attempts", status=403)
    await api(path, who="student02", status=403)
    await api(path + "/start", {}, who="student02", status=403)
    await api(path + "/start", {"status": "graded"}, who="student01", status=422)
    assert (await api(path, who="student01"))["status"] == "pending"
    started = await api(path + "/start", {}, who="student01")
    assert started["status"] == "in_progress"
    assert [q["id"] for q in started["questions"]] == [3, 1, 2]
    assert all(set(q) == {"id", "position", "content", "type", "options"} for q in started["questions"])
    assert await api(path + "/start", method="POST", who="student01") == started
    assert (await api("/attempts", who="student02"))[0]["status"] == "pending"


def submission(*answers):
    return {"answers": [{"question_id": n, "answer": a} for n, a in enumerate(answers, 1)]}


def snapshot(db):
    with db.connect() as conn:
        return (conn.execute(sa.select(attempts).order_by(attempts.c.id)).all(),
                conn.execute(sa.select(attempt_answers).order_by(attempt_answers.c.question_id)).all())


@pytest.mark.parametrize("values", [("A", "Fe", "AC"), ("B",), ()])
async def test_submit(api, db, values):
    path = await distribute(api)
    await api(path + "/start", {}, who="student01")
    await api(path + "/submit", submission(), who="student02", status=403)
    result = await api(path + "/submit", submission(*values), who="student01")
    assert result == await api(path, who="student01")
    assert result["status"] == "graded" and result["submitted_at"]
    assert result["score"] == (33.3 if values and values[0] == "A" else 0.0)
    records, answers = snapshot(db)
    assert next(r for r in records if r.id == result["id"]).graded_at
    assert [a.is_correct for a in answers] == [result["score"] > 0, False, False]
    assert [a.answer for a in answers] == list(values) + [""] * (3 - len(values))
    assert all(a.attempt_id == result["id"] for a in answers)


async def test_invalid_and_interrupted_submit(api, db):
    path = await distribute(api)
    await api(path + "/start", {}, who="student01")
    before = snapshot(db)
    duplicate = submission("A")
    duplicate["answers"] *= 2
    for body in [duplicate, submission("A", "B", "AB", "extra")]:
        await api(path + "/submit", body, who="student01", status=400)
    await api(path + "/submit", submission() | {"score": 100}, who="student01", status=422)
    with db.begin() as conn:
        conn.exec_driver_sql("""
            CREATE TRIGGER fail_submit BEFORE UPDATE OF status ON attempts
            BEGIN SELECT RAISE(ABORT, 'fail'); END
        """)
    await api(path + "/submit", submission("B"), who="student01", status=500)
    assert snapshot(db) == before


async def test_illegal_transitions(api, db):
    path = await distribute(api)
    before = snapshot(db)
    await api(path + "/submit", submission(), who="student01", status=400)
    assert snapshot(db) == before
    await api(path + "/start", {}, who="student01")
    await api(path + "/submit", method="POST", who="student01", status=400)
    await api(path + "/submit", submission("C"), who="student01")
    before = snapshot(db)
    for action, body in [("start", {}), ("submit", submission("B")), ("submit", None)]:
        await api(path + "/" + action, body, method="POST", who="student01", status=400)
        assert snapshot(db) == before


async def test_grade_retry(api, db):
    path = await distribute(api)
    await api(path + "/start", {}, who="student01")
    with db.begin() as conn:
        conn.exec_driver_sql("""
            CREATE TRIGGER fail_grade BEFORE UPDATE OF is_correct ON attempt_answers
            WHEN EXISTS (SELECT 1 FROM attempt_answers WHERE is_correct IS NOT NULL)
            BEGIN SELECT RAISE(ABORT, 'fail'); END
        """)
    submit = path + "/submit"
    await api(submit, submission(" A ", "", "b,a"), who="student01", status=500)
    saved = await api(path, who="student01")
    assert saved["status"] == "submitted" and saved["score"] is None
    records, answers = snapshot(db)
    assert all(r.graded_at is None for r in records)
    assert [a.answer for a in answers] == [" A ", "", "b,a"]
    assert all(a.is_correct is None for a in answers)
    assert await api("/wrong-questions", who="student01") == []
    pending = await api(path + "/result", who="student01")
    assert pending["score"] is None and "questions" not in pending
    await api(path + "/start", {}, who="student01", status=400)
    await api(submit, submission(), who="student01", status=400)
    await api(submit, method="POST", who="student02", status=403)
    await api(submit, method="POST", who="student01", status=500)
    assert snapshot(db) == (records, answers)
    with db.begin() as conn:
        conn.exec_driver_sql("DROP TRIGGER fail_grade")
    results = await race(db, *(
        api(submit, method="POST", who="student01", status=(200, 400)) for _ in range(2)
    ))
    [result] = [r for r in results if r]
    assert result["status"] == "graded" and result["score"] == 66.7
    assert result["submitted_at"] == saved["submitted_at"]
    assert [a.answer for a in snapshot(db)[1]] == [" A ", "", "b,a"]


async def test_result_access(api, db):
    path = await distribute(api)
    result = path + "/result"
    wrong = "/wrong-questions?student_id=3"
    for route in (result, wrong):
        await api(route, who=None, status=401)
        await api(route, who="student02", status=403)
        await api(route, who="other", status=403)
    await api("/wrong-questions", status=422)
    await api(result, who="student01", status=400)
    await api(path + "/start", {}, who="student01")
    await api(result, status=400)
    await api(path + "/submit", submission("A", " Cu ", "ba"), who="student01")
    data = await api(result, who="student01")
    assert data == await api(result) == await api(result, who="admin01")
    assert data["graded_at"] and data["score"] == 66.7
    assert [(q["id"], q["answer"], q["is_correct"]) for q in data["questions"]] == [
        (3, "ba", True), (1, "A", True), (2, " Cu ", False),
    ]
    [item] = await api(wrong)
    assert item == dict(data["questions"][2], source="考试", attempt_id=data["id"],
                        submitted_at=data["submitted_at"])
    assert await api(wrong, who="admin01") == [item]
    assert await api("/wrong-questions", who="student02") == []
    for publisher in (2, None):
        with db.begin() as conn:
            conn.execute(attempts.update().values(published_by=publisher))
        await api(result, status=403)
        assert await api(wrong) == []
        assert await api(result, who="student01") == data
        assert await api(result, who="admin01") == data
    with db.begin() as conn:
        conn.execute(attempts.update().values(published_by=1))
        conn.execute(classes.update().values(teacher_id=5))
    await api(result, status=403)
    await api(wrong, status=403)
    await api(result, who="other", status=403)


async def test_wrong_history(api, db):
    await distribute(api)
    for n, answer in enumerate(["B", "C", "A"], 1):
        if n > 1:
            await api("/papers", {"name": f"考试{n}"}, status=201)
            await api(f"/papers/{n}/questions", {"question_id": 1})
            await api(f"/papers/{n}/publish", {"class_id": 1}, who="admin01")
        record = (await api("/attempts", who="student01"))[0]
        path = f"/attempts/{record['id']}"
        await api(path + "/start", {}, who="student01")
        await api(path + "/submit", submission(answer), who="student01")
    with db.begin() as conn:
        conn.execute(attempts.update().values(submitted_at=sa.func.current_timestamp()))
        conn.exec_driver_sql("UPDATE attempts SET graded_at='2030-01-01' WHERE paper_id=1")
    items = await api("/wrong-questions", who="student01")
    assert [(q["id"], q["answer"]) for q in items] == [(1, "C"), (3, ""), (2, "")]
    visible = await api("/wrong-questions?student_id=3")
    assert [(q["id"], q["answer"]) for q in visible] == [(3, ""), (1, "B"), (2, "")]


async def test_submit_race(api, db):
    path = await distribute(api)
    await api(path + "/start", {}, who="student01")
    choices = [("A", "Fe", "AC"), ("B", "Cu", "AB")]
    results = await race(db, *(
        api(path + "/submit", submission(*values), who="student01", status=(200, 400))
        for values in choices
    ))
    assert results.count(None) == 1
    winner = 1 - results.index(None)
    assert results[winner] == await api(path, who="student01")
    assert tuple(r.answer for r in snapshot(db)[1]) == choices[winner]


async def test_two_students_and_supplement(api, db):
    first = await distribute(api)
    [second] = await api("/attempts", who="student02")
    other = f"/attempts/{second['id']}"
    await api(first + "/start", {}, who="student01")
    active = await api(other + "/start", {}, who="student02")
    await api(first + "/submit", submission("C", "Fe", "BC"), who="student01")
    assert (await api(other, who="student02"))["status"] == active["status"] == "in_progress"
    before, answers = snapshot(db)
    with db.begin() as conn:
        conn.execute(users.insert().values(
            username="later", name="新生", role="student", class_id=1, password_hash="x",
        ))
    assert snapshot(db) == (before, answers)
    assert await api(PUBLISH, {"class_id": 1}) == dict(status="published", class_id=1, added=1, skipped=2)
    after, saved = snapshot(db)
    assert after[:2] == before and after[2].status == "pending" and saved == answers
    await api(other + "/submit", submission("A"), who="student02")
    assert (await api(first, who="student01"))["status"] == "graded"
    assert [r for r in snapshot(db)[1] if r.attempt_id != second["id"]] == answers


async def test_enqueue_retry_and_reset(api, db):
    path = await distribute(api)
    await api(path + "/start", {}, who="student01")
    with db.begin() as conn:
        conn.exec_driver_sql("""
            CREATE TRIGGER fail_queue BEFORE INSERT ON review_tasks
            WHEN EXISTS (SELECT 1 FROM review_tasks)
            BEGIN SELECT RAISE(ABORT,'fail'); END
        """)
    await api(path + "/submit", submission("B", "x", "AB"), who="student01", status=500)
    records, answers = snapshot(db)
    assert all(r.score is None for r in records) and all(a.is_correct is None for a in answers)
    with db.begin() as conn:
        assert not conn.exec_driver_sql("SELECT * FROM review_tasks").all()
        conn.exec_driver_sql("DROP TRIGGER fail_queue")
    await api(path + "/submit", method="POST", who="student01")
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        ids = sql("SELECT id,question_id FROM review_tasks ORDER BY question_id").all()
        assert [q for _, q in ids] == [1, 2]
        sql("UPDATE review_tasks SET review_count=4,level=3")
        sql("UPDATE review_tasks SET level=5,due_at=NULL WHERE question_id=1")
    await api(path + "/submit", method="POST", who="student01", status=400)
    await api("/papers", {"name": "再考"}, status=201)
    for q in [1, 2]:
        await api("/papers/2/questions", {"question_id": q})
    await api("/papers/2/publish", {"class_id": 1})
    record = (await api("/attempts", who="student01"))[0]
    path = f"/attempts/{record['id']}"
    await api(path + "/start", {}, who="student01")
    await api(path + "/submit", submission("C", "y"), who="student01")
    with db.connect() as conn:
        rows = conn.exec_driver_sql("SELECT * FROM review_tasks ORDER BY question_id").all()
        assert [(r.id, r.question_id) for r in rows] == ids
        assert [r.last_answer for r in rows] == ["C", "y"]
        assert all(r.level == 0 and r.review_count == 4 for r in rows)
