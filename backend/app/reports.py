from datetime import UTC

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, select

from . import database, reviews
from .exams import visible_attempts
from .auth import get_current_user, require_class, require_self, visible_classes
from .database import (
    attempt_answers, attempts, paper_questions, papers, practice_records, review_tasks, users,
)
from .schemas import success

PAGE_SIZE = 20
router = APIRouter(prefix="/api/reports")


def mastery(conn, student_id):
    points = reviews.student_points(student_id).subquery()
    return conn.scalar(select(func.avg(1 - points.c.error_rate) * 100))


def profile(conn, student_id):
    t, r = attempts.c, review_tasks.c
    scores = conn.execute(select(t.score, t.graded_at, func.avg(t.score).over().label("average")).where(
        t.student_id == student_id, t.status == "graded",
    ).order_by(t.graded_at.desc(), t.id.desc()).limit(5)).all()
    due = conn.scalar(select(func.count()).where(
        r.student_id == student_id, r.due_at < reviews.due_cutoff(),
    ))
    return scores, due, reviews.ranked_points(conn, student_id)


@router.get("/student")
def student_report(student_id: int | None = None, user=Depends(get_current_user)):
    if user.role == "student":
        if student_id is None:
            student_id = user.id
        require_self(user, student_id)
    elif student_id is None:
        raise HTTPException(422, "请选择学生")

    u, r = users.c, review_tasks.c
    target = select(u.name).where(u.id == student_id, u.role == "student")
    if user.role != "student":
        target = target.where(u.class_id.in_(visible_classes(user).with_only_columns(database.classes.c.id)))
    with database.engine.connect() as conn:
        conn.exec_driver_sql("BEGIN")
        name = conn.scalar(target)
        if name is None:
            raise HTTPException(403, "无权查看该学生报告")
        level = mastery(conn, student_id)
        scores, due, weak = profile(conn, student_id)
        has_records = bool(scores or conn.scalar(select(practice_records.c.id).where(
            practice_records.c.student_id == student_id,
        ).limit(1)) or conn.scalar(select(r.id).where(r.student_id == student_id, r.due_at.is_not(None)).limit(1)))
        return success(dict(
            student_id=student_id, name=name, has_data=level is not None, has_records=has_records,
            mastery=level or 0, weak_points=weak,
            recent_scores=[dict(score=s.score, graded_at=s.graded_at.replace(tzinfo=UTC)) for s in reversed(scores)],
            average_score=scores[0].average if scores else None, due_review_count=due,
        ))


def class_students(conn, class_id, page):
    t, u, a = attempts.c, users.c, attempt_answers.c
    enrolled = (u.role == "student") & (u.class_id == class_id)
    total = conn.scalar(select(func.count()).where(enrolled))
    current = select(u.id, u.name).where(enrolled).order_by(u.id).limit(PAGE_SIZE).offset(
        (page - 1) * PAGE_SIZE
    ).subquery()
    latest = select(
        t.id, t.student_id, t.status, t.score,
        func.row_number().over(partition_by=t.student_id, order_by=(
            (t.status == "graded").desc(), t.graded_at.desc(), t.published_at.desc(), t.id.desc(),
        )).label("rank"),
    ).where(t.class_id == class_id).subquery()
    last = latest.c
    wrong = func.count(a.question_id).filter(a.is_correct.is_(False))
    u = current.c
    rows = conn.execute(select(u.id, u.name, last.status, last.score, wrong.label("wrong_count")).select_from(
        current.outerjoin(latest, (last.student_id == u.id) & (last.rank == 1))
        .outerjoin(attempt_answers, a.attempt_id == last.id)
    ).group_by(u.id).order_by(u.id)).mappings()
    return total, [dict(row, wrong_count=row["wrong_count"] if row["status"] == "graded" else None) for row in rows]


def exam_summary(conn, class_id, paper_id, page, user):
    t, u, a, pq = attempts.c, users.c, attempt_answers.c, paper_questions.c
    selected = (t.class_id == class_id) & (t.paper_id == paper_id)
    readable = (t.status == "graded") & t.id.in_(visible_attempts(user))
    roster = conn.execute(select(
        u.id, u.name, t.status, case((readable, t.id)).label("attempt_id"),
        case((readable, t.score)).label("score"),
    ).select_from(
        attempts.join(users, t.student_id == u.id)
    ).where(selected).order_by(u.id).limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE)).mappings().all()
    total, pending, active, graded, average = conn.execute(select(
        func.count(), func.count().filter(t.status == "pending"),
        func.count().filter(t.status == "in_progress"), func.count().filter(t.status == "graded"),
        func.avg(t.score).filter(t.status == "graded"),
    ).where(selected)).one()
    counts = dict(total=total, pending=pending, submitted=total - pending - active, in_progress=active)
    correct = dict(conn.execute(select(a.question_id, func.count()).select_from(
        attempt_answers.join(attempts)
    ).where(selected, t.status == "graded", a.is_correct.is_(True)).group_by(a.question_id)).all())
    ids = conn.scalars(select(pq.question_id).where(pq.paper_id == paper_id).order_by(pq.position))
    questions = [dict(question_id=qid, correct_rate=correct.get(qid, 0) / graded if graded else None)
                 for qid in ids]
    return dict(average_score=average, counts=counts, submissions=roster, questions=questions)


def class_points(class_id):
    t, a = attempts.c, attempt_answers.c
    answers = select(a.question_id, a.is_correct).select_from(attempt_answers.join(attempts)).where(
        t.class_id == class_id, t.status == "graded",
    ).subquery()
    return reviews.point_counts(answers)


@router.get("/class")
def class_report(class_id: int, paper_id: int | None = None, student_page: int = Query(1, ge=1),
                 submission_page: int = Query(1, ge=1), user=Depends(get_current_user)):
    require_class(user, class_id)
    t, p = attempts.c, papers.c
    with database.engine.connect() as conn:
        # SQLite 默认不会为 SELECT 开启事务，名单、分母和逐题计数必须共享快照。
        conn.exec_driver_sql("BEGIN")
        exams = conn.execute(select(p.id, p.name).select_from(attempts.join(papers)).where(
            t.class_id == class_id,
        ).group_by(p.id).order_by(func.max(t.published_at).desc(), p.id.desc())).mappings().all()
        if paper_id is None and exams:
            paper_id = exams[0]["id"]
        if paper_id is not None and not any(e["id"] == paper_id for e in exams):
            raise HTTPException(404, "该班没有这次考试")
        points = conn.execute(class_points(class_id).order_by(
            database.knowledge_points.c.id,
        )).mappings().all()
        student_total, students = class_students(conn, class_id, student_page)
        return success(dict(
            exams=exams, exam_count=len(exams), paper_id=paper_id, points=points,
            student_total=student_total, students=students,
            **exam_summary(conn, class_id, paper_id, submission_page, user),
        ))
