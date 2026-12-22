"""对话原文、LangGraph SQLite 3.2 检查点与手动复习。"""

import sqlalchemy as sa
from alembic import op

revision = "0012_chat"
down_revision = "0011_practice_difficulty"


def review_columns(nullable):
    # SQLite 重建表时 Alembic 不复制匿名 CHECK。
    check = sa.CheckConstraint("(level IN (0,1,2,3,4) AND due_at IS NOT NULL) OR (level = 5 AND due_at IS NULL)")
    with op.batch_alter_table("review_tasks", table_args=(check,)) as batch:
        batch.alter_column("last_answer", existing_type=sa.Text(), nullable=nullable)
        batch.alter_column("last_correct", existing_type=sa.Boolean(), nullable=nullable)


def upgrade():
    review_columns(True)
    op.execute("""CREATE TABLE chat_messages (
        id INTEGER PRIMARY KEY, thread_id TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('user','assistant')), content TEXT NOT NULL
    )""")
    op.create_index("ix_chat_thread", "chat_messages", ["thread_id", "id"])
    op.execute("""CREATE TABLE checkpoints (
        thread_id TEXT NOT NULL, checkpoint_ns TEXT NOT NULL DEFAULT '',
        checkpoint_id TEXT NOT NULL, parent_checkpoint_id TEXT,
        type TEXT, checkpoint BLOB, metadata BLOB,
        PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
    )""")
    op.execute("""CREATE TABLE writes (
        thread_id TEXT NOT NULL, checkpoint_ns TEXT NOT NULL DEFAULT '',
        checkpoint_id TEXT NOT NULL, task_id TEXT NOT NULL,
        task_path TEXT NOT NULL DEFAULT '', idx INTEGER NOT NULL, channel TEXT NOT NULL,
        type TEXT, value BLOB,
        PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
    )""")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM review_tasks WHERE last_answer IS NULL OR last_correct IS NULL LIMIT 1")):
        raise RuntimeError("请先处理尚无作答记录的手动复习任务")
    review_columns(False)
    for table in ("writes", "checkpoints", "chat_messages"):
        op.drop_table(table)
