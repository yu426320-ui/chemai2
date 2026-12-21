from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa

from app import reviews
from app.database import attempts, review_tasks
from test_exams import api, distribute, submission

pytestmark = pytest.mark.anyio
NOW = datetime(2030, 1, 1, 16, tzinfo=UTC)
DUE = "/reviews/due"
WEAK = "/reports/weak-points"
STUDENT = "student01"


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(reviews, "now_utc", lambda: NOW)


def add_task(conn, qid, days=0, student=3):
    conn.execute(review_tasks.insert().values(
        student_id=student, question_id=qid, level=0, last_answer="错", last_correct=False,
        due_at=NOW + timedelta(days=days),
    ))


async def test_due(api, db, clock):
    assert await api(DUE, who=STUDENT) == []
    with db.begin() as conn:
        add_task(conn, 1, 0.9)
        add_task(conn, 2, 1)
        add_task(conn, 3, -7)
        add_task(conn, 2, -8, 4)
    rows = await api(DUE, who=STUDENT)
    assert [r["question_id"] for r in rows] == [3, 1]
    assert set(rows[0]) == {"id", "question_id", "type", "content", "options", "due_at", "level"}
    assert rows[0]["level"] == 0


@pytest.mark.parametrize("qid,answer", [(1, " A "), (2, "3Fe+2O2→Fe3O4"), (3, "b,a")])
async def test_progress(api, db, clock, qid, answer):
    with db.begin() as conn:
        add_task(conn, qid, -7)
    path = "/reviews/1/answer"
    previous = "错"
    for level, days in enumerate([3, 7, 14, 30, None], 1):
        data = await api(path, {"answer": answer}, who=STUDENT)
        assert data["level"] == level and data["is_correct"]
        assert data["previous_answer"] == previous and data["answer"] == answer
        assert data["correct_answer"] and "analysis" in data
        previous = answer
        if days:
            assert datetime.fromisoformat(data["due_at"]) == NOW + timedelta(days=days)
        else:
            assert data["due_at"] is None
    await api(path, {"answer": answer}, who=STUDENT, status=409)
    assert await api(DUE, who=STUDENT) == []
    with db.connect() as conn:
        assert conn.scalar(sa.select(review_tasks.c.review_count)) == 5


async def test_rejections_and_reset(api, db, clock):
    path = "/reviews/1/answer"
    body = {"answer": "x"}
    await api(path, body, who=STUDENT, status=404)
    with db.begin() as conn:
        add_task(conn, 1)
    for who, code in [(None, 401), ("teacher01", 403), ("admin01", 403), ("student02", 403)]:
        await api(path, body, who=who, status=code)
    await api(path, body | {"is_correct": True}, who=STUDENT, status=422)
    with db.begin() as conn:
        conn.exec_driver_sql("CREATE TRIGGER fail BEFORE UPDATE ON review_tasks BEGIN SELECT RAISE(ABORT,'x'); END")
    await api(path, body, who=STUDENT, status=500)
    with db.begin() as conn:
        assert conn.scalar(sa.select(review_tasks.c.review_count)) == 0
        conn.exec_driver_sql("DROP TRIGGER fail")
    for level in range(5):
        with db.begin() as conn:
            conn.execute(review_tasks.update().values(level=level))
        data = await api(path, body, who=STUDENT)
        assert not data["is_correct"] and data["level"] == 0
        assert datetime.fromisoformat(data["due_at"]) == NOW + timedelta(days=1)


async def test_exam_to_review(api, db, monkeypatch):
    path = await distribute(api)
    await api(path + "/start", {}, who=STUDENT)
    await api(path + "/submit", submission("B"), who=STUDENT)
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        graded = conn.scalar(sa.select(attempts.c.graded_at).where(attempts.c.status == "graded"))
        sql("DELETE FROM question_knowledge_points")
        sql("DELETE FROM knowledge_points")
        sql("INSERT INTO knowledge_points(id,name) VALUES(1,'甲'),(2,'乙')")
        sql("INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(1,1),(1,2)")
        sql("INSERT INTO practice_records(id,student_id,question_id,is_correct) VALUES(NULL,3,1,1),(NULL,3,1,0),(NULL,4,1,1)")
        sql("INSERT INTO papers (id,status) VALUES(2,'published')")
        sql("INSERT INTO attempts (id,paper_id,student_id,class_id,published_at,status) "
            "VALUES(3,2,3,1,CURRENT_TIMESTAMP,'submitted')")
        sql("INSERT INTO attempt_answers VALUES(3,1,'',NULL)")
        task = conn.execute(sa.select(review_tasks).where(review_tasks.c.question_id == 1)).one()
        assert task.due_at == graded + timedelta(days=1)
    before = await api(WEAK, who=STUDENT)
    assert [x["name"] for x in before] == ["甲", "乙"]
    for row in before:
        assert (row["wrong_count"], row["answer_count"]) == (2, 3)
        assert row["error_rate"] == pytest.approx(2 / 3)
    now = task.due_at.replace(tzinfo=UTC)
    monkeypatch.setattr(reviews, "now_utc", lambda: now)
    assert task.id in [r["id"] for r in await api(DUE, who=STUDENT)]
    url = f"/reviews/{task.id}/answer"
    for answer, level, days in [("A", 1, 3), ("B", 0, 1)]:
        data = await api(url, {"answer": answer}, who=STUDENT)
        assert data["level"] == level and datetime.fromisoformat(data["due_at"]) == now + timedelta(days=days)
        now += timedelta(days=days)
        assert await api(WEAK, who=STUDENT) == before
    await api("/knowledge-points/2/merge", {"target_id": 1})
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM practice_records").scalar() == 3
        assert conn.exec_driver_sql("SELECT count(*) FROM attempt_answers WHERE question_id=1").scalar() == 2
    assert await api(WEAK, who=STUDENT) == before[:1]


async def test_ranking(api, db):
    for who, status in [(None, 401), ("teacher01", 403), ("admin01", 403)]:
        await api(WEAK, who=who, status=status)
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        sql("DELETE FROM question_knowledge_points")
        sql("DELETE FROM knowledge_points")
        for i, q in enumerate([1, 2, 3, 2, 2], 1):
            sql("INSERT INTO knowledge_points(id,name) VALUES(?,?)", (i, str(i)))
            sql("INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(?,?)", (q, i))
        for q, correct in [(1, 0), (2, 0), (2, 1), (3, 0), (3, 0)]:
            sql("INSERT INTO practice_records(id,student_id,question_id,is_correct) VALUES(NULL,3,?,?)", (q, correct))
    assert await api(WEAK + "?student_id=3", who="student02") == []
    assert [r["knowledge_point_id"] for r in await api(WEAK, who=STUDENT)] == [3, 2, 4]


async def test_seed_and_point_editor(api):
    rows = sorted(await api("/questions"), key=lambda row: row["id"])
    assert [r["knowledge_point_ids"] for r in rows] == [[1], [1], [2]]
    payload = dict(content="新题", type="blank", options=[], answer="水", difficulty=2)
    created = await api("/questions", dict(payload, knowledge_point_ids=[2, 1, 2]), status=201)
    path = f"/questions/{created['id']}"
    assert created["knowledge_point_ids"] == [1, 2]
    assert (await api(path, payload, method="PUT"))["knowledge_point_ids"] == [1, 2]
    await api("/questions", dict(payload, knowledge_point="水"), status=422)
    for invalid in [[99], ["1"], [True], [0], None]:
        await api(path, {"knowledge_point_ids": invalid}, method="PATCH", status=422)
    reviewed = await api(path + "/review", {"review_status": "approved"})
    assert reviewed["knowledge_point_ids"] == [1, 2]
    assert "knowledge_point_ids" not in (await api("/questions", who=STUDENT))[0]


async def test_history_sources(api, db):
    path = await distribute(api)
    await api(path + "/start", {}, who=STUDENT)
    await api(path + "/submit", submission("B", "3Fe+2O2→Fe3O4", "AB"), who=STUDENT)
    history = "/wrong-questions?review=true"
    await api(history, status=403)
    [exam] = await api(history, who=STUDENT)
    assert exam["source"] == "考试"
    url = f"/reviews/{exam['task_id']}/answer"
    await api(url, {"answer": "C"}, who=STUDENT)
    await api(url, {"answer": "A"}, who=STUDENT)
    [wrong] = await api(history, who=STUDENT)
    assert wrong["source"] == "复习" and wrong["answer"] == "C"
    assert await api(history, who="student02") == []
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct,answer,answered_at) "
                             "VALUES(3,2,0,'Fe',CURRENT_TIMESTAMP)")
    practice = next(r for r in await api(history, who=STUDENT) if r["id"] == 2)
    assert practice["source"] == "练习" and practice["task_id"] is None
    retry = "/wrong-questions/2/answer"
    await api(retry, {"answer": "Fe"}, who="student02", status=404)
    await api("/wrong-questions/1/answer", {"answer": "A"}, who=STUDENT, status=409)
    result = await api(retry, {"answer": "3Fe+2O2→Fe3O4"}, who=STUDENT)
    assert result["is_correct"] and result["level"] is None
    with db.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(review_tasks)) == 1


async def test_multiple_labels_replace_and_clear(api, db):
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(2,2)")
    path = "/questions/2"
    kept = await api(path, {"difficulty": 3}, method="PATCH")
    assert kept["knowledge_point_ids"] == [1, 2]
    changed = await api(path, {"knowledge_point_ids": [2]}, method="PATCH")
    assert changed["knowledge_point_ids"] == [2]
    assert (await api(path, {"knowledge_point_ids": []}, method="PATCH"))["knowledge_point_ids"] == []
    with db.connect() as conn:
        assert not conn.exec_driver_sql("SELECT * FROM question_knowledge_points WHERE question_id=2").all()


async def test_retry_keeps_previous_and_last_wrong(api, db, clock):
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct,answer) "
                             "VALUES(3,1,0,'B'),(3,1,0,'D')")
    path = "/wrong-questions/1/answer"
    before = await api(WEAK, who=STUDENT)
    for previous, answer in [("D", "C"), ("C", "A"), ("A", "B")]:
        data = await api(path, {"answer": answer}, who=STUDENT)
        assert data["previous_answer"] == previous
        [row] = await api("/wrong-questions?review=true", who=STUDENT)
        assert row["answer"] == ("C" if answer == "A" else answer)
        assert row["source"] == "复习" and row["task_id"] is None
        assert await api(WEAK, who=STUDENT) == before
    assert await api("/wrong-questions?review=true", who="student02") == []


async def test_all_correct_is_not_weak(api, db):
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct) VALUES(3,1,1),(3,2,1)")
    assert await api(WEAK, who=STUDENT) == []
