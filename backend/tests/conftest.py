from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient

from app import database
from app.main import app


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def db(monkeypatch):
    temp = database.ROOT / ".venv" / "tmp"
    temp.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=temp) as directory:
        path = Path(directory) / "test.db"
        engine = sa.create_engine(sa.URL.create("sqlite", database=str(path)))
        monkeypatch.setattr(database, "engine", engine)
        try:
            command.upgrade(Config(database.ROOT / "backend/alembic.ini"), "head")
            yield engine
        finally:
            engine.dispose()


@pytest.fixture
async def client(db):
    # HTTPX 默认不运行启动逻辑，只有测试启动和重启时才显式触发种子初始化。
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as session:
        yield session
