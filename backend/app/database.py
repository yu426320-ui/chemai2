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
    sa.Column("name", sa.String),
    sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id")),
    sa.CheckConstraint("status IN ('draft', 'published')"),
)
paper_questions = sa.Table(
    "paper_questions", metadata,
    sa.Column("paper_id", sa.Integer, sa.ForeignKey("papers.id"), primary_key=True),
    sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id", ondelete="RESTRICT"), primary_key=True),
    sa.Column("position", sa.Integer, nullable=False),
    sa.UniqueConstraint("paper_id", "position", name="uq_paper_position"),
)
attempts = sa.Table(
    "attempts", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("paper_id", sa.Integer, sa.ForeignKey("papers.id"), nullable=False),
    sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("class_id", sa.Integer, sa.ForeignKey("classes.id"), nullable=False),
    sa.Column("published_by", sa.Integer, sa.ForeignKey("users.id")),
    sa.Column("published_at", sa.DateTime, nullable=False),
    sa.Column("status", sa.String, nullable=False),
    sa.Column("submitted_at", sa.DateTime),
    sa.Column("score", sa.Float),
    sa.Column("graded_at", sa.DateTime),
    sa.CheckConstraint("status IN ('pending', 'in_progress', 'submitted', 'graded')"),
    sa.UniqueConstraint("paper_id", "student_id"),
)
attempt_answers = sa.Table(
    "attempt_answers", metadata,
    sa.Column("attempt_id", sa.Integer, sa.ForeignKey("attempts.id"), primary_key=True),
    sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), primary_key=True),
    sa.Column("answer", sa.Text, nullable=False),
    sa.Column("is_correct", sa.Boolean),
)

review_tasks = sa.Table(
    "review_tasks", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), nullable=False),
    sa.Column("level", sa.Integer, nullable=False),
    sa.Column("due_at", sa.DateTime),
    sa.Column("last_answer", sa.Text),
    sa.Column("last_correct", sa.Boolean),
    sa.Column("reviewed_at", sa.DateTime),
    sa.Column("review_wrong_at", sa.DateTime),
    sa.Column("review_wrong_answer", sa.Text),
    sa.Column("review_count", sa.Integer, nullable=False, server_default="0"),
    sa.UniqueConstraint("student_id", "question_id"),
    sa.CheckConstraint("(level IN (0,1,2,3,4) AND due_at IS NOT NULL) OR (level = 5 AND due_at IS NULL)"),
)
sa.Index("ix_review_due", review_tasks.c.student_id, review_tasks.c.due_at)

knowledge_points = sa.Table(
    "knowledge_points", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("name", sa.String, nullable=False),
    sa.Column("parent_id", sa.Integer, sa.ForeignKey("knowledge_points.id")),
    sa.Column("aliases", sa.JSON, nullable=False, server_default="[]"),
    sqlite_autoincrement=True,
)
question_knowledge_points = sa.Table(
    "question_knowledge_points", metadata,
    sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("knowledge_point_id", sa.Integer, sa.ForeignKey("knowledge_points.id"), primary_key=True),
    sa.Column("weight", sa.Float, nullable=False, server_default="1.0"),
)
practice_records = sa.Table(
    "practice_records", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), nullable=False),
    sa.Column("is_correct", sa.Boolean, nullable=False),
    sa.Column("answer", sa.Text),
    sa.Column("answered_at", sa.DateTime),
    sa.Column("target_difficulty", sa.Integer, sa.CheckConstraint("target_difficulty IN (1,2,3)")),
    sa.Column("difficulty", sa.Integer, sa.CheckConstraint("difficulty IN (1,2,3)")),
)

review_retries = sa.Table(
    "review_retries", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), nullable=False),
    sa.Column("answer", sa.Text, nullable=False),
    sa.Column("is_correct", sa.Boolean, nullable=False),
    sa.Column("answered_at", sa.DateTime, nullable=False),
)
