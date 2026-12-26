"""保存提问场景，供跨入口重试使用。"""

import sqlalchemy as sa
from alembic import op

revision = "0013_chat_scene"
down_revision = "0012_chat"


def upgrade():
    op.add_column("chat_messages", sa.Column("scene", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("chat_messages", "scene")
