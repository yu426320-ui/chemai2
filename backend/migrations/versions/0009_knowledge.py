"""为已有知识点增加上级和别名。"""

from alembic import op

revision = "0009_knowledge"
down_revision = "0008_review_retries"


def rebuild_points(autoincrement):
    # SQLite 只能在建表时指定 AUTOINCREMENT。暂存关联以便全程保持外键检查开启。
    op.execute("CREATE TEMP TABLE saved_links AS SELECT * FROM question_knowledge_points")
    op.execute("DELETE FROM question_knowledge_points")
    with op.batch_alter_table("knowledge_points", recreate="always",
                              table_kwargs={"sqlite_autoincrement": autoincrement}):
        pass
    op.execute("INSERT INTO question_knowledge_points SELECT * FROM saved_links")
    op.execute("DROP TABLE saved_links")


def upgrade():
    rebuild_points(True)
    op.execute("ALTER TABLE knowledge_points ADD COLUMN parent_id INTEGER REFERENCES knowledge_points(id)")
    op.execute("ALTER TABLE knowledge_points ADD COLUMN aliases JSON NOT NULL DEFAULT '[]'")


def downgrade():
    op.drop_column("knowledge_points", "aliases")
    op.drop_column("knowledge_points", "parent_id")
    rebuild_points(False)
