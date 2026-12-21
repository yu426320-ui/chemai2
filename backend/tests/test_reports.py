from datetime import timedelta

import pytest

from app.database import attempts, classes, papers, practice_records, users
from test_exams import api, distribute, submission
from test_reviews import NOW, add_task, clock

pytestmark = pytest.mark.anyio
ME = "/reports/student"
CLASS = "/reports/class?class_id=1"
STUDENT = "student01"


async def test_mastery(api, db):
    empty = await api(ME, who=STUDENT)
    assert empty["average_score"] is None
    assert not empty["has_records"] and not empty["has_data"]
    assert empty["mastery"] == empty["due_review_count"] == 0
    assert empty["weak_points"] == empty["recent_scores"] == []
    with db.begin() as conn:
        conn.execute(practice_records.insert().values(student_id=3, question_id=3, is_correct=False))
    assert not (await api(ME, who=STUDENT))["has_data"]
    with db.begin() as conn:
        conn.execute(practice_records.insert().values(student_id=3, question_id=3, is_correct=False))
    zero = await api(ME, who=STUDENT)
    assert zero["has_data"] and zero["mastery"] == 0
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(1,2)")
        conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct) VALUES(3,1,1),(3,1,1)")
    report = await api(ME, who=STUDENT)
    assert report["mastery"] == 75
    assert report["weak_points"] == await api("/reports/weak-points", who=STUDENT)
    assert len(report["weak_points"]) == 1
    await api("/knowledge-points/2/merge", {"target_id": 1})
    assert (await api(ME, who=STUDENT))["mastery"] == 50


async def test_trend(api, db, clock):
    with db.begin() as conn:
        for i, score in enumerate([10, 20, 30, 40, 50, 0, None], 1):
            conn.execute(papers.insert().values(id=i, status="published", created_by=1, name=str(i)))
            conn.execute(attempts.insert().values(
                paper_id=i, student_id=3, class_id=1, published_at=NOW, submitted_at=NOW,
                status="graded" if score is not None else "submitted", score=score,
                graded_at=NOW + timedelta(minutes=i) if score is not None else None,
            ))
        for qid, days in enumerate([-1, 0.99, 1], 1):
            add_task(conn, qid, days)
    data = await api(ME, who=STUDENT)
    assert [r["score"] for r in data["recent_scores"]] == [20, 30, 40, 50, 0]
    assert data["average_score"] == 25
    assert data["due_review_count"] == 2 and data["has_records"] and not data["has_data"]


async def test_student_scope(api, db):
    path = ME + "?student_id=3"
    await api(ME, who=None, status=401)
    await api(ME, status=422)
    await api(path, who="student02", status=403)
    await api(path, who="other", status=403)
    assert await api(path) == await api(path, who="admin01") == await api(ME, who=STUDENT)
    with db.begin() as conn:
        conn.execute(classes.insert().values(id=2, teacher_id=5, name="乙班"))
        conn.execute(users.update().where(users.c.id == 3).values(class_id=2))
    await api(path, status=403)
    await api(path, who="other")


async def test_class_scope(api, db):
    await api(CLASS, who=None, status=401)
    for who in [STUDENT, "other"]:
        await api(CLASS, who=who, status=403)
    await api("/reports/class", status=422)
    assert (await api(CLASS))["exam_count"] == 0
    await api(CLASS + "&paper_id=1", status=404)
    path = await distribute(api)
    await api(path + "/start", {}, who=STUDENT)
    await api(path + "/submit", submission("A"), who=STUDENT)
    data = await api(CLASS)
    assert data == await api(CLASS, who="admin01")
    assert data["students"][0]["score"] == (await api(ME, who=STUDENT))["recent_scores"][0]["score"] == 33.3
    assert data["students"][0]["wrong_count"] == 2
    assert data["students"][1]["score"] is None
    with db.begin() as conn:
        conn.execute(classes.insert().values(id=2, name="乙班", teacher_id=5))
        conn.execute(users.update().where(users.c.id == 3).values(class_id=2))
    assert (await api(CLASS))["points"] == data["points"]
    await api(ME + "?student_id=3", status=403)
    other = "/reports/class?class_id=2"
    await api(other + "&paper_id=1", who="other", status=404)
    with db.begin() as conn:
        conn.execute(attempts.update().where(attempts.c.student_id == 4).values(class_id=2))
    assert (await api(other, who="other"))["points"] == []
    assert (await api(CLASS))["counts"]["total"] == 1


async def test_submissions(api, db):
    path = await distribute(api)
    assert all(q["correct_rate"] is None for q in (await api(CLASS))["questions"])
    for student, url, answer in [(STUDENT, path, "AB"), ("student02", "/attempts/2", "")]:
        await api(url + "/start", {}, who=student)
        await api(url + "/submit", submission("", "", answer), who=student)
    with db.begin() as conn:
        for i, status in enumerate(["submitted", "in_progress", "pending"], 6):
            conn.execute(users.insert().values(id=i, username=str(i), name=str(i), password_hash="x",
                                               role="student", class_id=1))
            conn.execute(attempts.insert().values(paper_id=1, student_id=i, class_id=1,
                                                  published_at=NOW, status=status))
        conn.exec_driver_sql("INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(1,2)")
    data = await api(CLASS)
    assert data["average_score"] == pytest.approx(16.65)
    assert data["counts"] == dict(total=5, submitted=3, in_progress=1, pending=1)
    assert [q["correct_rate"] for q in data["questions"]] == [0.5, 0, 0]
    assert data["students"][0]["wrong_count"] == 2
    assert len(data["submissions"]) == 5


async def test_class_weighting(api, db):
    with db.begin() as conn:
        for i in range(1, 10):
            conn.execute(papers.insert().values(id=i, status="published", created_by=1, name=str(i)))
            conn.exec_driver_sql("INSERT INTO paper_questions VALUES(?,1,1)", (i,))
            for student in ([3, 4] if i == 1 else [4]):
                stamp = NOW + timedelta(days=i)
                key = conn.execute(attempts.insert().values(
                    paper_id=i, student_id=student, class_id=1, published_at=stamp,
                    status="graded", score=0 if i == 1 else 100, graded_at=stamp,
                )).inserted_primary_key[0]
                conn.exec_driver_sql("INSERT INTO attempt_answers VALUES(?,1,'',?)", (key, i != 1))
        conn.execute(practice_records.insert().values(student_id=3, question_id=1, is_correct=False))
    latest = await api(CLASS)
    assert latest["paper_id"] == latest["exam_count"] == 9
    assert latest["students"][1]["score"] == 100
    assert latest["points"] == (await api(CLASS + "&paper_id=1"))["points"]
    assert latest["points"][0]["error_rate"] == 0.2


async def test_grading_during_report(api, db):
    from sqlalchemy import event
    from app.exams import grade_answers

    path = await distribute(api)
    await api(path + "/start", {}, who=STUDENT)
    await api(path + "/submit", submission("A"), who=STUDENT)
    # WAL 允许另一连接在读快照仍打开时提交判分，无需依赖线程调度。
    with db.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA journal_mode=WAL").scalar() == "wal"
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE attempts SET status='submitted' WHERE id=2")
        conn.exec_driver_sql("INSERT INTO attempt_answers(attempt_id,question_id,answer) VALUES(2,1,'A'),(2,2,''),(2,3,'AB')")

    def finish_grading(conn, cursor, statement, params, context, many):
        if "attempt_answers.is_correct IS 1" in statement:
            with db.begin() as writer:
                score = grade_answers(writer, {"id": 2, "paper_id": 1})
                writer.execute(attempts.update().where(attempts.c.id == 2).values(
                    status="graded", score=score, graded_at=NOW,
                ))

    event.listen(db, "before_cursor_execute", finish_grading)
    try:
        before = await api(CLASS)
    finally:
        event.remove(db, "before_cursor_execute", finish_grading)
    assert [q["correct_rate"] for q in before["questions"]] == [0, 1, 0]
    after = await api(CLASS)
    assert [q["correct_rate"] for q in after["questions"]] == [0.5, 1, 0]
    assert before["average_score"] == 33.3 and after["average_score"] == 50


async def test_roster_pages(api, db):
    with db.begin() as conn:
        for i in range(20):
            conn.execute(users.insert().values(username=str(i), name=str(i), role="student",
                                               password_hash="x", class_id=1))
    await distribute(api)
    first = await api(CLASS)
    second = await api(CLASS + "&student_page=2&submission_page=2")
    assert first["student_total"] == first["counts"]["total"] == 22
    assert first["counts"] == second["counts"]
    for key in ["submissions", "students"]:
        assert len(first[key]) == 20 and len(second[key]) == 2
        assert len({s["id"] for s in first[key] + second[key]}) == 22
    await api(CLASS + "&student_page=0", status=422)
