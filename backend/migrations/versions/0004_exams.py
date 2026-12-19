"""补齐卷子信息、题序和学生作答。"""

import sqlalchemy as sa
from alembic import op

revision = "0004_exams"
down_revision = "0003_papers"


def upgrade():
    # 原表已被题单引用，直接扩列，旧卷没有可推断的创建者。
    op.add_column("papers", sa.Column("name", sa.String))
    op.execute("ALTER TABLE papers ADD COLUMN created_by INTEGER REFERENCES users(id)")
    op.add_column("paper_questions", sa.Column("position", sa.Integer))
    op.execute("""
        UPDATE paper_questions AS q SET position = (
            SELECT count(*) FROM paper_questions AS p
            WHERE p.paper_id = q.paper_id AND p.question_id <= q.question_id
        )
    """)
    with op.batch_alter_table("paper_questions") as batch:
        batch.alter_column("position", existing_type=sa.Integer, nullable=False)
        batch.create_unique_constraint("uq_paper_position", ["paper_id", "position"])

    op.create_table(
        "attempts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("paper_id", sa.Integer, sa.ForeignKey("papers.id"), nullable=False),
        sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("class_id", sa.Integer, sa.ForeignKey("classes.id"), nullable=False),
        sa.Column("published_at", sa.DateTime, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("submitted_at", sa.DateTime),
        sa.Column("score", sa.Float),
        sa.Column("graded_at", sa.DateTime),
        sa.CheckConstraint("status IN ('pending', 'in_progress', 'submitted', 'graded')"),
        sa.UniqueConstraint("paper_id", "student_id"),
    )
    op.create_table(
        "attempt_answers",
        sa.Column("attempt_id", sa.Integer, sa.ForeignKey("attempts.id"), primary_key=True),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), primary_key=True),
        sa.Column("answer", sa.Text, nullable=False),
    )


def downgrade():
    op.drop_table("attempt_answers")
    op.drop_table("attempts")
    with op.batch_alter_table("paper_questions") as batch:
        batch.drop_constraint("uq_paper_position", type_="unique")
        batch.drop_column("position")
    op.drop_column("papers", "created_by")
    op.drop_column("papers", "name")
