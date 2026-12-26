from collections import deque

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, PositiveInt
from sqlalchemy import case, func, select

from . import database, grading
from .database import practice_records, question_knowledge_points, questions
from .exams import student, write_transaction
from .reviews import now_utc, ranked_points
from .schemas import success

router = APIRouter(prefix="/api/practice")


def progress_id(conn, student_id):
    p = practice_records.c
    return conn.scalar(select(p.id).where(p.student_id == student_id).order_by(p.id.desc()).limit(1)) or 0


def progress(conn, student_id, through=None):
    p = practice_records.c
    history = select(p.question_id, p.is_correct).where(p.student_id == student_id).order_by(p.answered_at, p.id)
    if through is not None:
        history = history.where(p.id <= through)
    recent = deque(maxlen=20)
    target, streak = 2, 0
    for question_id, correct in conn.execute(history):
        recent.append(question_id)
        if not correct:
            target, streak = max(1, target - 1), 0
        elif streak:
            target, streak = min(3, target + 1), 0
        else:
            streak = 1
    return target, list(recent)


def candidates(point_id):
    q = questions.c
    query = select(q.id, q.content, q.type, q.options, q.difficulty).where(q.review_status == "approved")
    if point_id is not None:
        links = question_knowledge_points
        query = query.join(links, q.id == links.c.question_id).where(links.c.knowledge_point_id == point_id)

    return query


def choose(conn, point_id, target, recent, exclude=()):
    q = questions.c
    query = candidates(point_id)
    if exclude:
        query = query.where(q.id.not_in(exclude))
    # 每题按最早可入选的轮次排序，同一轮次随机抽取。
    fresh = q.id.not_in(recent)
    priority = case(
        (fresh & (q.difficulty == target), 0),
        (fresh, 1),
        (q.id.not_in(recent[-10:]), 2),
        (q.id.not_in(recent[-5:]), 3),
        else_=4,
    )
    return conn.execute(query.order_by(priority, func.random()).limit(1)).mappings().first()


@router.get("/next")
def next_question(user=Depends(student)):
    with database.engine.connect() as conn:
        conn.exec_driver_sql("BEGIN")
        points = ranked_points(conn, user.id)
        version = progress_id(conn, user.id)
        target, recent = progress(conn, user.id, version)
        if not points:
            question = choose(conn, None, 2, recent)
            message = "先做几道题，系统才能找到你的弱项" if question else "暂无题"
            return success(dict(question=question, progress_id=version, cold_start=True, message=message))
        for point in points:
            question = choose(conn, point["knowledge_point_id"], target, recent)
            if question:
                return success(dict(question=question, progress_id=version, cold_start=False, message=None))
        return success(dict(question=None, cold_start=False, message="该知识点暂无题"))


@router.get("/questions/{question_id}")
def recommended_question(question_id: PositiveInt, user=Depends(student)):
    with database.engine.connect() as conn:
        if question_id >= 2**63:
            raise HTTPException(404, "练习题不可用")
        item = conn.execute(candidates(None).where(questions.c.id == question_id)).mappings().first()
        if not item:
            raise HTTPException(404, "练习题不可用")
        return success(dict(question=item, progress_id=progress_id(conn, user.id), cold_start=False, message=None))


class PracticeAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    question_id: PositiveInt
    progress_id: int | None = Field(default=None, ge=0, lt=2**63)
    answer: str


@router.post("/answer")
def answer_question(body: PracticeAnswer, user=Depends(student)):
    if body.question_id >= 2**63:  # SQLite INTEGER 为有符号 64 位。
        raise HTTPException(404, "练习题不可用")
    q = questions.c
    with write_transaction() as conn:
        item = conn.execute(select(q.type, q.answer, q.analysis, q.difficulty).where(
            q.id == body.question_id, q.review_status == "approved",
        )).first()
        if item is None:
            raise HTTPException(404, "练习题不可用")
        correct = grading.correct(item.type, item.answer, body.answer)
        conn.execute(practice_records.insert().values(
            student_id=user.id, question_id=body.question_id, answer=body.answer,
            is_correct=correct, difficulty=item.difficulty, answered_at=now_utc(),
            target_difficulty=progress(conn, user.id, body.progress_id)[0],
        ))
        return success(dict(answer=body.answer, is_correct=correct,
                            correct_answer=item.answer, analysis=item.analysis))
