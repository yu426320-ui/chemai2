from contextlib import contextmanager
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, literal, select, union_all
from sqlalchemy.dialects.sqlite import insert

from . import database, grading
from .auth import get_current_user, require_owner, require_role, require_self, visible_classes
from .database import attempts, attempt_answers, paper_questions, papers, questions, users
from .schemas import success
from .schedule import EXIT_LEVEL, enqueue_mistakes

router = APIRouter(prefix="/api")

TRANSITIONS = {
    "draft": {"add": "draft", "remove": "draft", "publish": "published"},
    "published": {"publish": "published"},
    "pending": {"start": "in_progress"},
    "in_progress": {"start": "in_progress", "submit": "submitted"},
    "submitted": {"grade": "graded"},
    "graded": {},
}


def transition(status, action):
    target = TRANSITIONS[status].get(action)
    if target is None:
        reason = {
            "published": "已发布的卷子不能修改",
            "pending": "请先开始作答",
            "submitted": "已经交过了",
            "graded": "已判分，不能再次作答",
        }
        raise HTTPException(400, reason.get(status, "当前状态不允许此操作"))
    return target


class ExamInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class NewPaper(ExamInput):
    name: str = Field(pattern=r"\S")


class AddQuestion(ExamInput):
    question_id: int


@contextmanager
def write_transaction():
    with database.engine.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        yield conn


def get_paper(conn, paper_id, user):
    require_role(user, "teacher")
    paper = conn.execute(select(papers).where(
        papers.c.id == paper_id, papers.c.created_by.is_not(None),
    )).first()
    if paper is None:
        raise HTTPException(404, "卷子不存在")
    if user.role != "admin" and paper.created_by != user.id:
        raise HTTPException(403, "不是这份卷子的创建者")
    return paper


def public_questions(conn, paper_id):
    q = questions.c
    rows = conn.execute(
        select(q.id, q.content, q.type, q.options)
        .select_from(paper_questions.join(questions))
        .where(paper_questions.c.paper_id == paper_id)
        .order_by(paper_questions.c.position)
    )
    return [dict(row, position=i) for i, row in enumerate(rows.mappings(), 1)]


@router.post("/papers", status_code=201)
def create_paper(body: NewPaper, user=Depends(get_current_user)):
    require_role(user, "teacher")
    with database.engine.begin() as conn:
        return success(conn.execute(papers.insert().values(
            name=body.name.strip(), created_by=user.id, status="draft",
        ).returning(papers)).mappings().one())


def page_rows(conn, query, page):
    if page is None:
        return conn.execute(query).mappings().all()
    total = conn.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = conn.execute(query.limit(20).offset((page - 1) * 20)).mappings().all()
    return {"items": rows, "total": total}


@router.get("/papers")
def list_papers(page: int | None = Query(None, ge=1, le=10**9), user=Depends(get_current_user)):
    require_role(user, "teacher")
    query = (
        select(papers, func.count(paper_questions.c.question_id).label("question_count"))
        .select_from(papers.outerjoin(paper_questions))
        .where(papers.c.created_by.is_not(None))
        .group_by(papers.c.id).order_by(papers.c.id.desc())
    )
    if user.role == "teacher":
        query = query.where(papers.c.created_by == user.id)
    with database.engine.connect() as conn:
        return success(page_rows(conn, query, page))


@router.get("/papers/{paper_id}")
def paper_detail(paper_id: int, user=Depends(get_current_user)):
    with database.engine.connect() as conn:
        paper = get_paper(conn, paper_id, user)
        return success(dict(paper._mapping, questions=public_questions(conn, paper_id)))


@router.get("/papers/{paper_id}/classes")
def published_classes(paper_id: int, user=Depends(get_current_user)):
    with database.engine.connect() as conn:
        get_paper(conn, paper_id, user)
        c, t = database.classes.c, attempts.c
        query = visible_classes(user).where(c.id.in_(select(t.class_id).where(
            t.paper_id == paper_id, t.id.in_(visible_attempts(user))
        ))).order_by(c.id)
        return success([dict(id=row.id, name=row.name) for row in conn.execute(query)])


@router.post("/papers/{paper_id}/questions")
def add_question(paper_id: int, body: AddQuestion, user=Depends(get_current_user)):
    with write_transaction() as conn:
        paper = get_paper(conn, paper_id, user)
        question = conn.execute(select(questions).where(questions.c.id == body.question_id)).first()
        if question is None:
            raise HTTPException(404, "题目不存在")
        require_owner(user, question.created_by)
        transition(paper.status, "add")
        if question.review_status != "approved":
            raise HTTPException(400, "只能添加已通过的题目")
        items = paper_questions.c
        last = conn.scalar(select(func.max(items.position)).where(items.paper_id == paper_id))
        result = conn.execute(insert(paper_questions).values(
            paper_id=paper_id, question_id=question.id, position=(last or 0) + 1,
        ).on_conflict_do_nothing(index_elements=[items.paper_id, items.question_id]))
        return success({"changed": result.rowcount == 1, "questions": public_questions(conn, paper_id)})


def paper_question_owners(conn, paper_id, question_id=None):
    # 管理员可以跨创建者加题，卷主不一定拥有卷内每道题。
    query = (
        select(questions.c.created_by).distinct()
        .select_from(paper_questions.join(questions))
        .where(paper_questions.c.paper_id == paper_id)
    )
    if question_id is not None:
        query = query.where(paper_questions.c.question_id == question_id)
    return conn.scalars(query).all()


@router.delete("/papers/{paper_id}/questions/{question_id}")
def remove_question(paper_id: int, question_id: int, user=Depends(get_current_user)):
    with write_transaction() as conn:
        paper = get_paper(conn, paper_id, user)
        for owner in paper_question_owners(conn, paper_id, question_id):
            require_owner(user, owner)
        transition(paper.status, "remove")
        result = conn.execute(paper_questions.delete().where(
            paper_questions.c.paper_id == paper_id, paper_questions.c.question_id == question_id,
        ))
        return success({"changed": result.rowcount == 1, "questions": public_questions(conn, paper_id)})


class Publish(ExamInput):
    class_id: int


def roster(conn, class_id, user):
    if conn.execute(visible_classes(user).where(database.classes.c.id == class_id)).first() is None:
        raise HTTPException(403, "无权访问该班级")
    return select(users.c.id).where(users.c.role == "student", users.c.class_id == class_id)


@router.get("/classes/{class_id}/student-count")
def student_count(class_id: int, user=Depends(get_current_user)):
    with database.engine.connect() as conn:
        return success({"count": conn.scalar(roster(conn, class_id, user).with_only_columns(func.count()))})


@router.post("/papers/{paper_id}/publish")
def publish(paper_id: int, body: Publish, user=Depends(get_current_user)):
    with write_transaction() as conn:
        paper = get_paper(conn, paper_id, user)
        students = conn.scalars(roster(conn, body.class_id, user)).all()
        owners = paper_question_owners(conn, paper_id)
        for owner in owners:
            require_owner(user, owner)
        if not owners:
            raise HTTPException(400, "卷子里还没有题")
        if not students:
            raise HTTPException(400, "该班还没有学生")
        status = transition(paper.status, "publish")
        if status != paper.status:
            conn.execute(papers.update().where(papers.c.id == paper_id).values(status=status))
        statement = insert(attempts).values(
            paper_id=paper_id, class_id=body.class_id, published_by=user.id,
            published_at=datetime.now(UTC), status="pending",
        ).on_conflict_do_nothing(index_elements=["paper_id", "student_id"])
        added = conn.execute(statement, [{"student_id": sid} for sid in students]).rowcount
        return success({"status": status, "class_id": body.class_id,
                        "added": added, "skipped": len(students) - added})


def student(user=Depends(get_current_user)):
    if user.role != "student":
        raise HTTPException(403, "仅学生可以作答")
    return user


summaries = select(
    attempts.c.id, attempts.c.paper_id, papers.c.name, attempts.c.student_id,
    attempts.c.status, attempts.c.published_at, attempts.c.submitted_at, attempts.c.score,
).select_from(attempts.join(papers))


def get_attempt(conn, attempt_id, user):
    row = conn.execute(summaries.where(attempts.c.id == attempt_id)).mappings().first()
    if row is None:
        raise HTTPException(404, "作答记录不存在")
    require_self(user, row["student_id"])
    return row


@router.get("/attempts")
def list_attempts(page: int | None = Query(None, ge=1, le=10**9), user=Depends(student)):
    query = summaries.where(attempts.c.student_id == user.id).order_by(attempts.c.id.desc())
    with database.engine.connect() as conn:
        return success(page_rows(conn, query, page))


@router.get("/attempts/{attempt_id}")
def attempt_detail(attempt_id: int, user=Depends(student)):
    with database.engine.connect() as conn:
        return success(get_attempt(conn, attempt_id, user))


@router.post("/attempts/{attempt_id}/start")
def start_attempt(attempt_id: int, body: ExamInput | None = None, user=Depends(student)):
    with write_transaction() as conn:
        row = get_attempt(conn, attempt_id, user)
        status = transition(row["status"], "start")
        if row["status"] != status:
            conn.execute(attempts.update().where(attempts.c.id == attempt_id).values(status=status))
        return success(dict(row, status=status, questions=public_questions(conn, row["paper_id"])))


def visible_attempts(user):
    query = select(attempts.c.id)
    if user.role == "student":
        return query.where(attempts.c.student_id == user.id)
    if user.role == "teacher":
        classes = visible_classes(user).with_only_columns(database.classes.c.id)
        return query.where(attempts.c.published_by == user.id, attempts.c.class_id.in_(classes))
    require_role(user, "admin")
    return query


def question_results():
    q, a, p = questions.c, attempt_answers.c, paper_questions.c
    return select(
        q.id, p.position, q.type, q.content, q.options, a.answer,
        q.answer.label("correct_answer"), q.analysis, a.is_correct,
    ).select_from(
        attempts.join(attempt_answers).join(questions).join(
            paper_questions, (p.paper_id == attempts.c.paper_id) & (p.question_id == q.id),
        )
    )


@router.get("/attempts/{attempt_id}/result")
def attempt_result(attempt_id: int, user=Depends(get_current_user)):
    with database.engine.connect() as conn:
        query = summaries.add_columns(attempts.c.graded_at).where(
            attempts.c.id == attempt_id, attempts.c.id.in_(visible_attempts(user)),
        )
        row = conn.execute(query).mappings().first()
        if row is None:
            if conn.scalar(select(attempts.c.id).where(attempts.c.id == attempt_id)) is None:
                raise HTTPException(404, "作答记录不存在")
            raise HTTPException(403, "无权查看该答卷")
        if row["status"] == "submitted":
            return success(row)
        if row["status"] != "graded":
            raise HTTPException(400, "尚未交卷")
        items = question_results().where(attempts.c.id == attempt_id).order_by(paper_questions.c.position)
        return success(dict(row, questions=conn.execute(items).mappings().all()))


@router.get("/wrong-questions")
def wrong_questions(student_id: int | None = None, review: bool = False,
                    page: int | None = Query(None, ge=1, le=10**9), source: str | None = None,
                    queued: bool = False, user=Depends(get_current_user)):
    if review and user.role != "student":
        raise HTTPException(403, "仅学生可查看个人复习记录")
    if user.role == "student":
        if student_id is not None:
            require_self(user, student_id)
        student_id = user.id
    if student_id is None:
        raise HTTPException(422, "请指定学生")
    t = attempts.c
    scope = visible_attempts(user).where(t.student_id == student_id)
    with database.engine.connect() as conn:
        if user.role == "teacher" and conn.scalar(scope) is None:
            member = select(users.c.id).where(
                users.c.id == student_id, users.c.role == "student",
                users.c.class_id.in_(visible_classes(user).with_only_columns(database.classes.c.id)),
            )
            if conn.scalar(member) is None:
                raise HTTPException(403, "无权查看该学生")
        if review:
            return success(review_history(conn, student_id, page=page, source=source, queued=queued))
        query = question_results().add_columns(t.id.label("attempt_id"), t.submitted_at).where(
            t.id.in_(scope), t.status == "graded", attempt_answers.c.is_correct.is_(False),
        ).order_by(t.submitted_at.desc(), t.id.desc(), paper_questions.c.position)
        latest = {}
        for item in conn.execute(query).mappings():
            if item["id"] not in latest:
                latest[item["id"]] = dict(item, source="考试")
        return success(list(latest.values()))


def review_history(conn, student_id, question_id=None, *, page=None, source=None, queued=False):
    # 同时刻按来源优先级和记录编号取最后一条。列表和单题重做使用相同规则。
    a, t = attempt_answers.c, attempts.c
    p, r, h = database.practice_records.c, database.review_tasks.c, database.review_retries.c
    exam = select(a.question_id, a.answer, t.submitted_at, t.id).join_from(
        attempts, attempt_answers
    ).where(t.student_id == student_id, t.status == "graded", a.is_correct.is_(False))
    practice = select(p.question_id, p.answer, p.answered_at, p.id).where(
        p.student_id == student_id, p.is_correct.is_(False))
    reviews = select(r.question_id, r.review_wrong_answer, r.review_wrong_at, r.id).where(
        r.student_id == student_id, r.review_wrong_at.is_not(None))
    retries = select(h.question_id, h.answer, h.answered_at, h.id).where(
        h.student_id == student_id, h.is_correct.is_(False))
    sources = []
    for rank, (label, query) in enumerate([("考试", exam), ("练习", practice), ("复习", reviews), ("复习", retries)]):
        if question_id is not None:
            query = query.where(query.selected_columns.question_id == question_id)
        sources.append(query.add_columns(literal(label).label("source"), literal(rank).label("priority")))
    wrong = union_all(*sources).subquery()
    w = wrong.c
    ranked = select(wrong, func.row_number().over(
        partition_by=w.question_id, order_by=(w.submitted_at.desc(), w.priority.desc(), w.id.desc())
    ).label("rn")).subquery()
    latest = ranked.c
    q = questions.c
    query = select(q.id, q.content, q.type, q.options, q.answer.label("correct_answer"), q.analysis,
                   latest.answer, latest.submitted_at, latest.source, literal(False).label("is_correct"),
                   case((r.level != EXIT_LEVEL, r.id)).label("task_id"), r.level).select_from(
        questions.join(ranked, latest.question_id == q.id)
        .outerjoin(database.review_tasks, (r.question_id == q.id) & (r.student_id == student_id))
    ).where(latest.rn == 1)
    if source:
        query = query.where(latest.source == source)
    if queued:
        query = query.where(r.level != EXIT_LEVEL)
    return page_rows(conn, query.order_by(latest.submitted_at.desc(), q.id), page)


class Answer(ExamInput):
    question_id: int
    answer: str


class Submission(ExamInput):
    answers: list[Answer]


def save_answers(attempt_id, body, user):
    with write_transaction() as conn:
        row = get_attempt(conn, attempt_id, user)
        status = transition(row["status"], "submit")
        ids = conn.scalars(select(paper_questions.c.question_id).where(
            paper_questions.c.paper_id == row["paper_id"],
        )).all()
        answers = {item.question_id: item.answer for item in body.answers}
        if len(answers) != len(body.answers) or answers.keys() - set(ids):
            raise HTTPException(400, "答案包含重复或卷外题号")
        conn.execute(attempt_answers.insert(), [
            {"attempt_id": attempt_id, "question_id": qid, "answer": answers.get(qid, "")}
            for qid in ids
        ])
        conn.execute(attempts.update().where(attempts.c.id == attempt_id).values(
            status=status, submitted_at=datetime.now(UTC),
        ))


def grade_answers(conn, row):
    a, q = attempt_answers.c, questions.c
    keys = conn.execute(select(q.id, q.type, q.answer).select_from(
        paper_questions.join(questions)
    ).where(paper_questions.c.paper_id == row["paper_id"])).all()
    target = a.attempt_id == row["id"]
    answers = dict(conn.execute(select(a.question_id, a.answer).where(target)).all())
    if not keys or answers.keys() != {key.id for key in keys}:
        raise ValueError("答卷与试题不匹配")
    count = 0
    for key in keys:
        correct = grading.correct(key.type, key.answer, answers[key.id])
        conn.execute(attempt_answers.update().where(target, a.question_id == key.id).values(
            is_correct=correct,
        ))
        count += correct
    return grading.score(count, len(keys))


@router.post("/attempts/{attempt_id}/submit")
def submit_attempt(attempt_id: int, body: Submission | None = None, user=Depends(student)):
    if body is not None:
        save_answers(attempt_id, body, user)

    # 收卷已单独提交，判分回滚时仍可用原答重试。
    try:
        with write_transaction() as conn:
            row = get_attempt(conn, attempt_id, user)
            status = transition(row["status"], "grade")
            if row["score"] is not None:
                raise HTTPException(400, "已有分数，不能重复判分")
            score = grade_answers(conn, row)
            graded_at = datetime.now(UTC)
            enqueue_mistakes(conn, attempt_id, user.id, graded_at)
            conn.execute(attempts.update().where(attempts.c.id == attempt_id).values(
                status=status, score=score, graded_at=graded_at,
            ))
            return success(get_attempt(conn, attempt_id, user))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, "答案已收，判分没完成") from exc
