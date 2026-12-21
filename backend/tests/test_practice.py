from types import SimpleNamespace

import pytest

from app.database import questions
from app.main import seed_demo
from app.practice import progress
from test_exams import api

pytestmark = pytest.mark.anyio
NEXT = "/practice/next"
ANSWER = "/practice/answer"
STUDENT = "student01"


def test_progress(db):
    seed_demo()
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        assert progress(conn, 3) == (2, [])
        sql("INSERT INTO practice_records(student_id,question_id,is_correct,answered_at) "
            "VALUES(3,1,1,'2026-01-01'),(3,2,0,NULL),(4,1,0,NULL),(3,3,1,'2026-01-01')")
    with db.begin() as conn:
        assert progress(conn, 3) == (2, [2, 1, 3])
        assert progress(conn, 4) == (1, [1])
        for correct, expected in zip([1,0,0,1,1,1,1,1,1,1,1], [2,1,1,1,2,2,3,3,3,3,3], strict=True):
            conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct,answered_at) "
                                 "VALUES(3,1,?,'2026-02-01')", (correct,))
            assert progress(conn, 3)[0] == expected


@pytest.fixture
def approved(api, db):
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE questions SET review_status='approved', difficulty=? WHERE id=?",
                             [(1, 1), (2, 2), (3, 3)])


@pytest.mark.parametrize("age", [21, 12])
async def test_windows(api, db, approved, monkeypatch, age):
    # 同轮优先大题号，使跳过 10 或 5 条窗口必然选错。
    monkeypatch.setattr("app.practice.func", SimpleNamespace(random=lambda: questions.c.id.desc()))
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        sql("UPDATE question_knowledge_points SET knowledge_point_id=1 WHERE question_id=3")
        ids = [3] * 21
        ids[-age], ids[-7] = 1, 2
        sql("INSERT INTO practice_records(student_id,question_id,is_correct) VALUES(3,?,0)",
            [(qid,) for qid in ids])
    for expected in (1, 2, 3):
        data = await api(NEXT, who=STUDENT)
        assert not data["cold_start"]
        assert data["question"]["id"] == expected
        with db.begin() as conn:
            conn.exec_driver_sql("UPDATE questions SET review_status='draft' WHERE id=?", (expected,))


async def test_ranked_scope(api, db, approved):
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        sql("INSERT INTO practice_records(student_id,question_id,is_correct) VALUES(3,1,0),(3,1,0)")
    # 目标一档在窗口内，优先选同点未做的二档题。
    assert (await api(NEXT, who=STUDENT))["question"]["id"] == 2
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE questions SET review_status='pending' WHERE id IN (1,2)")
    data = await api(NEXT, who=STUDENT)
    assert data["question"] is None and data["message"] == "该知识点暂无题"
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct) VALUES(3,3,0),(3,3,1)")
    assert (await api(NEXT, who=STUDENT))["question"]["id"] == 3


async def test_only_top_three_points(api, db, approved):
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        sql("INSERT INTO knowledge_points(id,name) VALUES(3,'电解质'),(4,'原子结构')")
        sql("UPDATE question_knowledge_points SET knowledge_point_id=3 WHERE question_id=2")
        sql("UPDATE questions SET review_status='pending' WHERE id IN (1,3)")
        conn.execute(questions.insert().values(id=4, content="第四弱项", type="blank", options=[],
                                              answer="氢", difficulty=1, review_status="approved", created_by=1))
        sql("INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(4,4)")
        sql("INSERT INTO practice_records(student_id,question_id,is_correct) VALUES(3,?,0)",
            [(1,), (3,), (2,), (4,)] * 2)
    assert (await api(NEXT, who=STUDENT))["question"]["id"] == 2
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE questions SET review_status='pending' WHERE id=2")
    assert (await api(NEXT, who=STUDENT))["question"] is None


async def test_cold_start(api, db):
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE questions SET review_status='approved' WHERE id=3")
    for _ in range(2):
        data = await api(NEXT, who=STUDENT)
        assert data["cold_start"] and data["message"] == "先做几道题，系统才能找到你的弱项"
        assert set(data["question"]) == {"id", "type", "content", "options", "difficulty"}
        assert data["question"]["id"] == 1
    with db.begin() as conn:
        assert not conn.exec_driver_sql("SELECT * FROM practice_records").all()
        conn.exec_driver_sql("UPDATE questions SET review_status='draft' WHERE id=1")
    assert (await api(NEXT, who=STUDENT))["question"]["id"] == 3
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE questions SET review_status='draft'")
    assert (await api(NEXT, who=STUDENT))["question"] is None


async def test_grading_and_next(api, db, approved):
    for qid, answer, correct in [(1, "B", False), (1, " A ", True), (2, "3Fe+2O2→Fe3O4", True), (3, "b,a", True)]:
        data = await api(ANSWER, {"question_id": qid, "answer": answer}, who=STUDENT)
        assert data["is_correct"] is correct and data["answer"] == answer
        assert data["correct_answer"] and "analysis" in data
        if answer == " A ":
            [point] = await api("/reports/weak-points", who=STUDENT)
            assert (point["answer_count"], point["wrong_count"]) == (2, 1)
            assert (await api(NEXT, who=STUDENT))["question"]["id"] == 2
        if qid == 2:
            with db.connect() as conn:
                assert progress(conn, 3)[0] == 2
    with db.connect() as conn:
        sql = conn.exec_driver_sql
        assert sql("SELECT student_id,question_id,difficulty,is_correct FROM practice_records "
                   "WHERE answered_at IS NOT NULL ORDER BY id").all() == [
            (3, 1, 1, 0), (3, 1, 1, 1), (3, 2, 2, 1), (3, 3, 3, 1),
        ]
        assert not sql("SELECT * FROM review_tasks").all()
    assert await api("/reports/weak-points", who="student02") == []


async def test_rejected(api, db):
    body = {"question_id": 1, "answer": "A"}
    for who, status in [(None, 401), ("teacher01", 403), ("admin01", 403)]:
        await api(NEXT, who=who, status=status)
        await api(ANSWER, body, who=who, status=status)
    for key in ("student_id", "is_correct", "difficulty"):
        await api(ANSWER, {**body, key: 1}, who=STUDENT, status=422)
    for qid in (2, 3, 999, 2**63 - 1, 2**63):
        await api(ANSWER, {**body, "question_id": qid}, who=STUDENT, status=404)
    with db.connect() as conn:
        assert not conn.exec_driver_sql("SELECT * FROM practice_records").all()
