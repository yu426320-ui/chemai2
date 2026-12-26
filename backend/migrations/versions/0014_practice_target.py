"""区分练习目标档和实际题目难度，既有记录保留未知。"""

import sqlalchemy as sa
from alembic import op

revision = "0014_practice_target"
down_revision = "0013_chat_scene"


def upgrade():
    op.add_column("practice_records", sa.Column("target_difficulty", sa.Integer,
                                                sa.CheckConstraint("target_difficulty IN (1,2,3)")))


def downgrade():
    op.drop_column("practice_records", "target_difficulty")
