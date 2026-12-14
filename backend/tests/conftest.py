import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient

from app import database
from app.main import app


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def db(monkeypatch, request):
    monkeypatch.setenv("CHEMAI_JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("CHEMAI_SEED_DEMO", "1")
    monkeypatch.setenv("CHEMAI_DEMO_PASSWORD", "test-only")
    temp = database.ROOT / ".venv" / "tmp"
    temp.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=temp) as directory:
        path = Path(directory) / "test.db"
        engine = database.create_engine(path)
        monkeypatch.setattr(database, "engine", engine)
        try:
            command.upgrade(Config(database.ROOT / "backend/alembic.ini"), getattr(request, "param", "head"))
            yield engine
        finally:
            engine.dispose()


@pytest.fixture
async def client(db):
    # HTTPX 默认不运行启动逻辑，只有测试启动和重启时才显式触发种子初始化。
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as session:
        yield session
