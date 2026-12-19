"""记录试卷对题目的引用。"""

import sqlalchemy as sa
from alembic import op

revision = "0003_papers"
down_revision = "0002_auth"


def upgrade():
    # 旧页面可能还持有已删题目的编号，禁止新题复用该编号。
    with op.batch_alter_table(
        "questions", recreate="always", table_kwargs={"sqlite_autoincrement": True},
    ):
        pass
    op.create_table(
        "papers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("status", sa.String, nullable=False),
        sa.CheckConstraint("status IN ('draft', 'published')"),
    )
    op.create_table(
        "paper_questions",
        sa.Column("paper_id", sa.Integer, sa.ForeignKey("papers.id"), primary_key=True),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id", ondelete="RESTRICT"), primary_key=True),
    )


def downgrade():
    op.drop_table("paper_questions")
    op.drop_table("papers")
    with op.batch_alter_table("questions", recreate="always"):
        pass
