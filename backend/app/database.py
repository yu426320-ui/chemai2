from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[2]


def create_engine(path):
    engine = sa.create_engine(sa.URL.create("sqlite", database=str(path)))

    @sa.event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


engine = create_engine(ROOT / "chemai.db")

metadata = sa.MetaData()
users = sa.Table(
    "users", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("username", sa.String, nullable=False, unique=True),
    sa.Column("name", sa.String, nullable=False),
    sa.Column("password_hash", sa.String, nullable=False),
    sa.Column("role", sa.String, nullable=False),
    sa.Column("class_id", sa.Integer, sa.ForeignKey("classes.id")),
    sa.Column("is_active", sa.Boolean(create_constraint=True), nullable=False, server_default="1"),
    sa.Column("auth_version", sa.Integer, nullable=False, server_default="0"),
    sa.CheckConstraint("role IN ('teacher', 'student', 'admin')"),
    sa.CheckConstraint("(role = 'student') = (class_id IS NOT NULL)"),
)
classes = sa.Table(
    "classes", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("name", sa.String, nullable=False),
    sa.Column("teacher_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
)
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
    sa.Column("created_by", sa.Integer, nullable=False),
    sa.Column("created_at", sa.DateTime, nullable=False, default=lambda: datetime.now(UTC)),
    sqlite_autoincrement=True,
)

papers = sa.Table(
    "papers", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("status", sa.String, nullable=False),
    sa.CheckConstraint("status IN ('draft', 'published')"),
)
paper_questions = sa.Table(
    "paper_questions", metadata,
    sa.Column("paper_id", sa.Integer, sa.ForeignKey("papers.id"), primary_key=True),
    sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id", ondelete="RESTRICT"), primary_key=True),
)
