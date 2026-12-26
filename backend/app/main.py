import json
import os
from contextlib import asynccontextmanager, contextmanager

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import func, inspect, select
from starlette.exceptions import HTTPException

from . import database
from .chat import router as chat_router
from .auth import (
    access_data, authenticate, get_current_user, get_refresh_user, issue_token,
    passwords, require_owner, require_role, signing_key, user_profile, visible_classes,
)
from .database import classes, knowledge_points, paper_questions, question_knowledge_points, questions, users
from .exams import router as exam_router
from .knowledge import router as knowledge_router
from .practice import router as practice_router
from .reviews import router as review_router
from .reports import router as report_router
from .schemas import Login, QuestionCreate, QuestionReview, ReviewStatus, success


def set_points(conn, question_id, question):
    links = question_knowledge_points
    ids = sorted(set(question.knowledge_point_ids))
    if ids and (ids[-1] > 2**63 - 1 or
                conn.scalar(select(func.count()).select_from(knowledge_points).where(knowledge_points.c.id.in_(ids))) != len(ids)):
        raise HTTPException(422, "知识点不存在，请重新选择")
    question_links = links.c.question_id == question_id
    existing = set(conn.scalars(select(links.c.knowledge_point_id).where(question_links)))
    if removed := existing.difference(ids):
        conn.execute(links.delete().where(question_links, links.c.knowledge_point_id.in_(removed)))
    if added := set(ids) - existing:
        conn.execute(links.insert(), [dict(question_id=question_id, knowledge_point_id=i) for i in added])

    if "primary_point_id" in question.model_fields_set:
        conn.execute(links.update().where(question_links).values(weight=1.0))
        if question.primary_point_id:
            conn.execute(links.update().where(
                question_links, links.c.knowledge_point_id == question.primary_point_id
            ).values(weight=2.0))


def classified(conn, rows):
    items = {row["id"]: dict(row, knowledge_point_ids=[]) for row in rows}
    if items:
        links = question_knowledge_points.c
        query = select(links.question_id, links.knowledge_point_id, links.weight).where(links.question_id.in_(items.keys()))
        for qid, point_id, weight in conn.execute(query.order_by(links.knowledge_point_id)):
            if weight == 2.0:
                items[qid]["primary_point_id"] = point_id
            items[qid]["knowledge_point_ids"].append(point_id)
    return list(items.values())


def seed_demo():
    password = os.environ.get("CHEMAI_DEMO_PASSWORD")
    if not password or password == os.environ.get("CHEMAI_JWT_SECRET"):
        raise RuntimeError("演示初始化需要独立的 CHEMAI_DEMO_PASSWORD")

    with database.engine.begin() as conn:
        # 在判空前取得 SQLite 写锁，避免并发启动时重复插入。
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        accounts = dict(conn.execute(select(users.c.username, users.c.id)).all())
        if accounts.get("teacher01", 1) != 1 or ("teacher01" not in accounts and 1 in accounts.values()):
            raise RuntimeError("teacher01 必须对应编号 1，请核实旧题归属")

        def add_user(username, name, role, **fields):
            if username not in accounts:
                conn.execute(users.insert().values(
                    username=username, name=name, role=role,
                    password_hash=passwords.hash(password), **fields,
                ))

        add_user("teacher01", "王老师", "teacher", id=1)
        add_user("admin01", "管理员", "admin")
        class_id = conn.scalar(select(classes.c.id).where(classes.c.name == "高一（1）班"))
        if class_id is None:
            class_id = conn.scalar(classes.insert().values(
                name="高一（1）班", teacher_id=1,
            ).returning(classes.c.id))
        add_user("student01", "李明", "student", class_id=class_id)
        add_user("student02", "张华", "student", class_id=class_id)

        if conn.scalar(select(questions.c.id).limit(1)) is not None:
            return
        ids = conn.scalars(questions.insert().values(created_by=1).returning(questions.c.id, sort_by_parameter_order=True), [
            {
                "content": "下列物质中属于电解质的是",
                "type": "single", "options": ["NaCl", "蔗糖", "CO2"],
                "answer": "A", "difficulty": 2, "review_status": "approved",
            },
            {
                "content": "配平：Fe + O2 → Fe3O4",
                "type": "blank", "options": [],
                "answer": "3Fe + 2O2 → Fe3O4", "difficulty": 2, "review_status": "draft",
            },
            {
                "content": "关于氧化还原反应，下列说法正确的是",
                "type": "multiple", "options": ["氧化剂得电子", "还原剂失电子", "化合价不变"],
                "answer": "AB", "difficulty": 3, "review_status": "pending",
            },
        ]).all()
        if inspect(conn).has_table("knowledge_points"):
            first, second = conn.scalars(knowledge_points.insert().returning(
                knowledge_points.c.id, sort_by_parameter_order=True
            ), [{"name": "氧化还原"}, {"name": "氧化还原反应"}]).all()
            for qid, point in zip(ids, (first, first, second), strict=True):
                conn.execute(question_knowledge_points.insert().values(question_id=qid, knowledge_point_id=point))


@asynccontextmanager
async def lifespan(app: FastAPI):
    signing_key()
    if os.environ.get("CHEMAI_SEED_DEMO") == "1":
        seed_demo()
    yield


app = FastAPI(lifespan=lifespan, redirect_slashes=False)
app.include_router(exam_router)
app.include_router(chat_router)
app.include_router(review_router)
app.include_router(report_router)
app.include_router(practice_router)
app.include_router(knowledge_router)


def failure(status, message, headers=None):
    return JSONResponse(
        {"success": False, "data": None, "error": message},
        status_code=status,
        headers=headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return failure(422, exc.errors()[0]["msg"])


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return failure(exc.status_code, str(exc.detail), exc.headers)


@app.exception_handler(Exception)
async def server_error(request: Request, exc: Exception):
    return failure(500, "服务器内部错误")


@app.get("/api/health")
def health():
    return success({"status": "ok"})


@app.post("/api/auth/login")
def login(credentials: Login):
    user = authenticate(credentials.username, credentials.password)
    return success({**access_data(user), "refresh_token": issue_token(user, "refresh")})


@app.post("/api/auth/refresh")
def refresh(user=Depends(get_refresh_user)):
    return success(access_data(user))


@app.get("/api/classes")
def list_classes(user=Depends(get_current_user)):
    query = visible_classes(user)
    with database.engine.connect() as conn:
        return success(conn.execute(query).mappings().all())


@app.get("/api/questions")
def list_questions(
    response: Response,
    difficulty: int | None = Query(None, ge=1, le=3),
    review_status: ReviewStatus | None = None,
    keyword: str = "",
    user=Depends(get_current_user),
):
    # 列表为空时也能同步当前身份，不改变题目数组和响应信封。
    response.headers["X-ChemAI-User"] = json.dumps(user_profile(user))
    q = questions.c
    query = select(questions)
    if user.role == "teacher":
        query = query.where(q.created_by == user.id)
    elif user.role == "student":
        query = select(q.id, q.content, q.type, q.options, q.difficulty).where(
            q.review_status == "approved",
        )
    if difficulty is not None:
        query = query.where(q.difficulty == difficulty)
    if review_status is not None:
        query = query.where(q.review_status == review_status)
    if keyword.strip():
        query = query.where(func.instr(q.content, keyword.strip()) > 0)
    query = query.order_by(q.created_at.desc(), q.id.desc())
    with database.engine.connect() as conn:
        if user.role == "student":
            return success(conn.execute(query).mappings().all())
        return success(classified(conn, conn.execute(query).mappings()))


@app.post("/api/questions", status_code=201)
def create_question(question: QuestionCreate, user=Depends(get_current_user)):
    require_role(user, "teacher")
    query = questions.insert().values(**question.model_dump(exclude={"knowledge_point_ids", "primary_point_id"}), created_by=user.id).returning(questions)
    with database.engine.begin() as conn:
        row = conn.execute(query).mappings().one()
        set_points(conn, row["id"], question)
        return success(classified(conn, [row])[0])


@contextmanager
def managed_question(question_id, user, *, write=True):
    require_role(user, "teacher")
    with database.engine.begin() as conn:
        if write:
            # 在读取前取得写锁，保证归属、状态和引用检查与写入一致。
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        target = questions.c.id == question_id
        current = conn.execute(select(questions).where(target)).mappings().one_or_none()
        if current is None:
            raise HTTPException(404, "题目不存在")
        require_owner(user, current["created_by"])
        yield conn, target, current


@app.patch("/api/questions/{question_id}")
@app.put("/api/questions/{question_id}")
def edit_question(question_id: int, changes: dict, request: Request, user=Depends(get_current_user)):
    with managed_question(question_id, user) as (conn, target, current):
        if current["review_status"] == "approved":
            raise HTTPException(409, "已通过的题不能修改")
        if not changes:
            raise HTTPException(422, "请提供要修改的题目字段")
        if request.method == "PATCH":
            original = {key: current[key] for key in QuestionCreate.model_fields if key in current}
            changes = original | changes
        if "primary_point_id" in changes and "knowledge_point_ids" not in changes:
            changes["knowledge_point_ids"] = classified(conn, [current])[0]["knowledge_point_ids"]
        try:
            question = QuestionCreate.model_validate(changes)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors()) from exc
        query = questions.update().where(target).values(**question.model_dump(exclude={"knowledge_point_ids", "primary_point_id"})).returning(questions)
        row = conn.execute(query).mappings().one()
        if "knowledge_point_ids" in changes or "primary_point_id" in changes:
            set_points(conn, question_id, question)
        return success(classified(conn, [row])[0])


@app.post("/api/questions/{question_id}/review")
def review_question(question_id: int, review: QuestionReview, user=Depends(get_current_user)):
    allowed = {"draft": {"pending", "approved"}, "pending": {"approved"}, "approved": set()}
    with managed_question(question_id, user) as (conn, target, current):
        if review.review_status not in allowed[current["review_status"]]:
            raise HTTPException(409, "当前审核状态不允许此操作，请刷新列表")
        query = questions.update().where(target).values(review_status=review.review_status)
        return success(classified(conn, conn.execute(query.returning(questions)).mappings())[0])


def paper_count(conn, question_id):
    return conn.scalar(select(func.count()).where(paper_questions.c.question_id == question_id))


def has_history(conn, question_id):
    return any(conn.scalar(select(table.c.id).where(table.c.question_id == question_id).limit(1)) is not None
               for table in (database.practice_records, database.review_tasks, database.review_retries))


@app.get("/api/questions/{question_id}/usage")
def question_usage(question_id: int, user=Depends(get_current_user)):
    with managed_question(question_id, user, write=False) as (conn, _, _):
        usage = {"paper_count": paper_count(conn, question_id)}
        if not usage["paper_count"] and has_history(conn, question_id):
            usage["has_history"] = True
        return success(usage)


@app.delete("/api/questions/{question_id}")
def delete_question(question_id: int, user=Depends(get_current_user)):
    with managed_question(question_id, user) as (conn, target, _):
        count = paper_count(conn, question_id)
        if count:
            raise HTTPException(409, f"这道题已被 {count} 份卷子使用，不能删除")
        if has_history(conn, question_id):
            raise HTTPException(409, "这道题已有练习或复习记录，不能删除")
        conn.execute(questions.delete().where(target))
        return success({"id": question_id})
