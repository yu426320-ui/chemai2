from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select
from starlette.exceptions import HTTPException

from . import database
from .database import questions
from .schemas import QuestionCreate


def seed_questions():
    with database.engine.begin() as conn:
        # 在判空前取得 SQLite 写锁，避免并发启动时重复插入。
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        if conn.scalar(select(questions.c.id).limit(1)) is not None:
            return
        conn.execute(questions.insert(), [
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
    seed_questions()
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


@app.get("/api/questions")
def list_questions():
    query = select(questions).order_by(questions.c.created_at.desc(), questions.c.id.desc())
    with database.engine.connect() as conn:
        return success(conn.execute(query).mappings().all())


@app.post("/api/questions", status_code=201)
def create_question(question: QuestionCreate):
    query = questions.insert().values(**question.model_dump()).returning(questions)
    with database.engine.begin() as conn:
        return success(conn.execute(query).mappings().one())
