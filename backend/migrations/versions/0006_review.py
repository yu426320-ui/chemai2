"""复习任务与弱项统计来源。"""

import sqlalchemy as sa
from alembic import op

revision = "0006_review"
down_revision = "0005_grading"


def upgrade():
    op.create_table(
        "review_tasks",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("level", sa.Integer, nullable=False),
        sa.Column("due_at", sa.DateTime),
        sa.Column("last_answer", sa.Text, nullable=False),
        sa.Column("last_correct", sa.Boolean, nullable=False),
        sa.Column("review_count", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint("student_id", "question_id"),
        sa.CheckConstraint("(level IN (0,1,2,3,4) AND due_at IS NOT NULL) OR (level = 5 AND due_at IS NULL)"),
    )
    op.create_index("ix_review_due", "review_tasks", ["student_id", "due_at"])

    op.create_table(
        "knowledge_points",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
    )
    op.create_table(
        "question_knowledge_points",
        sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("knowledge_point_id", sa.Integer, sa.ForeignKey("knowledge_points.id"), primary_key=True),
    )
    op.create_table(
        "practice_records",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("is_correct", sa.Boolean, nullable=False),
    )


def downgrade():
    op.drop_table("practice_records")
    op.drop_table("question_knowledge_points")
    op.drop_table("knowledge_points")
    op.drop_table("review_tasks")
