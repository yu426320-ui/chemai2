import os
import secrets
import shutil
from contextlib import contextmanager

from alembic import command
from alembic.config import Config

from app import database
from app.main import seed_demo


@contextmanager
def bind(path):
    previous = database.engine
    database.engine = database.create_engine(path)
    try:
        yield
    finally:
        database.engine.dispose()
        database.engine = previous


def baseline(path):
    os.environ["CHEMAI_JWT_SECRET"] = secrets.token_hex(32)
    os.environ["CHEMAI_DEMO_PASSWORD"] = secrets.token_urlsafe(20)
    os.environ["CHEMAI_SEED_DEMO"] = "0"
    with bind(path):
        command.upgrade(Config(database.ROOT / "backend/alembic.ini"), "head")
        seed_demo()


@contextmanager
def isolated(source, directory):
    with bind(shutil.copyfile(source, directory / "case.db")):
        yield


async def post(client, path, body, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = await client.post("/api/" + path, json=body, headers=headers)
    if not response.is_success:
        raise RuntimeError(f"{path} HTTP {response.status_code}")
    return response


async def login(client, role):
    response = await post(client, "auth/login", {
        "username": role + "01", "password": os.environ["CHEMAI_DEMO_PASSWORD"]})
    data = response.json()["data"]
    if data["user"]["role"] != role:
        raise RuntimeError("登录角色不符")
    return data["access_token"]


async def prepare(client, state):
    if state == "empty":
        return
    teacher = await login(client, "teacher")
    student = await login(client, "student")
    await post(client, "papers", {"name": "评测"}, teacher)
    await post(client, "papers/1/questions", {"question_id": 1}, teacher)
    await post(client, "papers/1/publish", {"class_id": 1}, teacher)
    records = await client.get("/api/attempts", headers={"Authorization": f"Bearer {student}"})
    path = f"attempts/{records.json()['data'][0]['id']}"
    await post(client, path + "/start", {}, student)
    if state == "active":
        return
    result = await post(client, path + "/submit", {"answers": [{"question_id": 1, "answer": "B"}]}, student)
    if result.json()["data"]["status"] != "graded":
        raise RuntimeError("未判分")
    if state == "due":
        with database.engine.begin() as conn:
            if conn.exec_driver_sql("UPDATE review_tasks SET due_at='2020-01-01 00:00:00'").rowcount != 1:
                raise RuntimeError("缺少复习任务")
