"""独立保存错题重做记录，区分最后一次作答和最后一次答错。"""

import sqlalchemy as sa
from alembic import op

revision = "0008_review_retries"
down_revision = "0007_review_details"


def upgrade():
    op.add_column("review_tasks", sa.Column("reviewed_at", sa.DateTime))
    op.create_table(
        "review_retries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("is_correct", sa.Boolean, nullable=False),
        sa.Column("answered_at", sa.DateTime, nullable=False),
    )


def downgrade():
    op.drop_table("review_retries")
    op.drop_column("review_tasks", "reviewed_at")
