from datetime import UTC, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import case, func, select, union_all

from . import database, grading
from .auth import require_self
from .database import (
    attempt_answers, attempts, knowledge_points, practice_records,
    question_knowledge_points, questions, review_retries, review_tasks,
)
from .exams import page_rows, review_history, student, write_transaction
from .schedule import EXIT_LEVEL, next_due
from .schemas import success

router = APIRouter(prefix="/api")
BEIJING = timezone(timedelta(hours=8))


def now_utc():
    return datetime.now(UTC)


def due_cutoff():
    today = now_utc().astimezone(BEIJING).replace(hour=0, minute=0, second=0, microsecond=0)
    return (today + timedelta(days=1)).astimezone(UTC)


def due_query(student_id):
    cutoff = due_cutoff()
    t, q = review_tasks.c, questions.c
    return select(t.id, t.question_id, t.level, t.due_at, q.content, q.type, q.options).select_from(
        review_tasks.join(questions)
    ).where(t.student_id == student_id, t.due_at < cutoff).order_by(t.due_at, t.id)


@router.get("/reviews/due")
def due(page: int | None = Query(None, ge=1, le=10**9), user=Depends(student)):
    query = due_query(user.id)
    with database.engine.connect() as conn:
        data = page_rows(conn, query, page)
        rows = data["items"] if page else data
        rows[:] = [dict(row, due_at=row.due_at.replace(tzinfo=UTC)) for row in rows]
        return success(data)


class ReviewAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str


@router.post("/reviews/{task_id}/answer")
def answer_review(task_id: int, body: ReviewAnswer, user=Depends(student)):
    with write_transaction() as conn:
        target = review_tasks.c.id == task_id
        task = conn.execute(select(review_tasks).where(target)).first()
        if task is None:
            raise HTTPException(404, "复习任务不存在")
        require_self(user, task.student_id)
        if task.level == EXIT_LEVEL:
            raise HTTPException(409, "该题已完成复习")
        q = conn.execute(select(questions).where(questions.c.id == task.question_id)).one()
        correct = grading.correct(q.type, q.answer, body.answer)
        level = task.level + 1 if correct else 0
        now = now_utc()
        due_at = next_due(now, level)
        mistake = {} if correct else dict(review_wrong_at=now, review_wrong_answer=body.answer)
        conn.execute(review_tasks.update().where(target).values(
            last_answer=body.answer, last_correct=correct, review_count=task.review_count + 1,
            level=level, due_at=due_at, reviewed_at=now, **mistake,
        ))
        return success(dict(answer=body.answer, previous_answer=task.last_answer,
                            correct_answer=q.answer, analysis=q.analysis, is_correct=correct,
                            level=level, due_at=due_at))


@router.post("/wrong-questions/{question_id}/answer")
def retry_history(question_id: int, body: ReviewAnswer, user=Depends(student)):
    with write_transaction() as conn:
        history = review_history(conn, user.id, question_id)
        if not history:
            raise HTTPException(404, "没有这道错题")
        item = history[0]
        if item["task_id"] is not None:
            raise HTTPException(409, "该题已在复习队列，请刷新列表")
        h, r = review_retries.c, review_tasks.c
        previous = conn.execute(select(h.answer, h.answered_at).where(
            h.student_id == user.id, h.question_id == question_id,
        ).order_by(h.answered_at.desc(), h.id.desc()).limit(1)).first()
        last_answer = item["answer"]
        last_at = item["submitted_at"] or datetime.min
        task = conn.execute(select(r.last_answer, r.reviewed_at).where(
            r.student_id == user.id, r.question_id == question_id,
        )).first()
        if task and (task.reviewed_at is None or task.reviewed_at >= last_at):
            last_answer = task.last_answer
            last_at = task.reviewed_at or last_at
        if previous and previous.answered_at >= last_at:
            last_answer = previous.answer
        correct = grading.correct(item["type"], item["correct_answer"], body.answer)
        conn.execute(review_retries.insert().values(
            student_id=user.id, question_id=question_id, answer=body.answer,
            is_correct=correct, answered_at=now_utc(),
        ))
        return success(dict(answer=body.answer, previous_answer=last_answer,
                            correct_answer=item["correct_answer"], analysis=item["analysis"],
                            is_correct=correct, level=None, due_at=None))


@router.get("/reports/weak-points")
def weak_points(user=Depends(student)):
    with database.engine.connect() as conn:
        return success(ranked_points(conn, user.id))


def ranked_points(conn, student_id):
    points = student_points(student_id).subquery()
    query = select(points).where(points.c.wrong_count > 0).order_by(
        points.c.error_rate.desc(), points.c.knowledge_point_id,
    ).limit(3)
    return conn.execute(query).mappings().all()


def student_points(student_id):
    a, t, p = attempt_answers.c, attempts.c, practice_records.c
    answers = union_all(
        select(a.question_id, a.is_correct).select_from(attempt_answers.join(attempts)).where(
            t.student_id == student_id, t.status == "graded",
        ),
        select(p.question_id, p.is_correct).where(p.student_id == student_id),
    ).subquery()
    return point_counts(answers).having(func.count() >= 2)


def point_counts(answers):
    links, k = question_knowledge_points.c, knowledge_points.c
    total = func.count()
    wrong = func.sum(case((answers.c.is_correct.is_(False), 1), else_=0))
    rate = wrong / total
    return select(
        k.id.label("knowledge_point_id"), k.name, total.label("answer_count"),
        wrong.label("wrong_count"), rate.label("error_rate"),
    ).select_from(answers.join(
        question_knowledge_points, answers.c.question_id == links.question_id,
    ).join(knowledge_points)).group_by(k.id, k.name)
