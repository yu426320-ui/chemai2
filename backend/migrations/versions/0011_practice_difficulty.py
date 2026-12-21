"""保留练习作答时的题目难度。"""

import sqlalchemy as sa
from alembic import op

revision = "0011_practice_difficulty"
down_revision = "0010_link_weight"


def upgrade():
    op.add_column("practice_records", sa.Column("difficulty", sa.Integer, sa.CheckConstraint("difficulty IN (1,2,3)")))


def downgrade():
    op.drop_column("practice_records", "difficulty")
