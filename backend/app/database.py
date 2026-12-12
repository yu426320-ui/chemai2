from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[2]
engine = sa.create_engine(sa.URL.create("sqlite", database=str(ROOT / "chemai.db")))

metadata = sa.MetaData()
questions = sa.Table(
    "questions",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("content", sa.Text, nullable=False),
    sa.Column("type", sa.String, nullable=False),
    sa.Column("options", sa.JSON, nullable=False),
    sa.Column("answer", sa.Text, nullable=False),
    sa.Column("analysis", sa.Text, nullable=False, default=""),
    sa.Column("difficulty", sa.Integer, nullable=False),
    sa.Column("review_status", sa.String, nullable=False, default="draft"),
    sa.Column("created_by", sa.Integer, nullable=False, default=1),
    sa.Column("created_at", sa.DateTime, nullable=False, default=lambda: datetime.now(UTC)),
)
