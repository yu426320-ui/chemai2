import json
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select
from starlette.exceptions import HTTPException

from . import database
from .auth import (
    access_data, authenticate, get_current_user, get_refresh_user, issue_token,
    passwords, require_owner, require_role, signing_key, user_profile, visible_classes,
)
from .database import classes, questions, users
from .schemas import Login, QuestionCreate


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
        conn.execute(questions.insert().values(created_by=1), [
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
        ])


@asynccontextmanager
async def lifespan(app: FastAPI):
    signing_key()
    if os.environ.get("CHEMAI_SEED_DEMO") == "1":
        seed_demo()
    yield


app = FastAPI(lifespan=lifespan, redirect_slashes=False)


def success(data):
    return {"success": True, "data": data, "error": None}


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
def list_questions(response: Response, user=Depends(get_current_user)):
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
    query = query.order_by(q.created_at.desc(), q.id.desc())
    with database.engine.connect() as conn:
        return success(conn.execute(query).mappings().all())


@app.post("/api/questions", status_code=201)
def create_question(question: QuestionCreate, user=Depends(get_current_user)):
    require_role(user, "teacher")
    query = questions.insert().values(**question.model_dump(), created_by=user.id).returning(questions)
    with database.engine.begin() as conn:
        return success(conn.execute(query).mappings().one())


@app.patch("/api/questions/{question_id}")
@app.put("/api/questions/{question_id}")
def edit_question(question_id: int, changes: dict, request: Request, user=Depends(get_current_user)):
    require_role(user, "teacher")
    target = questions.c.id == question_id
    with database.engine.begin() as conn:
        # 在读取原题前取得写锁，避免部分更新覆盖其他请求刚保存的字段。
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        current = conn.execute(select(questions).where(target)).mappings().one_or_none()
        if current is None:
            raise HTTPException(404, "题目不存在")
        require_owner(user, current["created_by"])
        if current["review_status"] == "approved":
            raise HTTPException(409, "已通过的题不能修改")
        if not changes:
            raise HTTPException(422, "请提供要修改的题目字段")
        if request.method == "PATCH":
            original = {key: current[key] for key in QuestionCreate.model_fields}
            changes = original | changes
        try:
            question = QuestionCreate.model_validate(changes)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors()) from exc
        query = questions.update().where(target).values(**question.model_dump()).returning(questions)
        return success(conn.execute(query).mappings().one())
