"""保留每次发布的操作人和逐题判定。"""

import sqlalchemy as sa
from alembic import op

revision = "0005_grading"
down_revision = "0004_exams"


def upgrade():
    op.execute("ALTER TABLE attempts ADD COLUMN published_by INTEGER REFERENCES users(id)")
    op.add_column("attempt_answers", sa.Column("is_correct", sa.Boolean))


def downgrade():
    op.drop_column("attempt_answers", "is_correct")
    op.drop_column("attempts", "published_by")
