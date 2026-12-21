"""为题目知识点关联补充等权默认值。"""

import sqlalchemy as sa
from alembic import op

revision = "0010_link_weight"
down_revision = "0009_knowledge"


def upgrade():
    op.add_column("question_knowledge_points", sa.Column("weight", sa.Float, nullable=False, server_default="1.0"))


def downgrade():
    op.drop_column("question_knowledge_points", "weight")
