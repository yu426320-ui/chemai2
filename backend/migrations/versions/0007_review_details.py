"""补齐演示标签和错题来源。"""

import sqlalchemy as sa
from alembic import op

revision = "0007_review_details"
down_revision = "0006_review"


def upgrade():
    op.add_column("review_tasks", sa.Column("review_wrong_at", sa.DateTime))
    op.add_column("review_tasks", sa.Column("review_wrong_answer", sa.Text))
    op.add_column("practice_records", sa.Column("answer", sa.Text))
    op.add_column("practice_records", sa.Column("answered_at", sa.DateTime))
    conn = op.get_bind()
    for qid, title, name in [
        (1, "下列物质中属于电解质的是", "氧化还原"),
        (2, "配平：Fe + O2 → Fe3O4", "氧化还原"),
        (3, "关于氧化还原反应，下列说法正确的是", "氧化还原反应"),
    ]:
        if not conn.exec_driver_sql("""
            SELECT 1 FROM questions WHERE id=? AND content=? AND created_by=1
            AND NOT EXISTS (SELECT 1 FROM question_knowledge_points WHERE question_id=?)
        """, (qid, title, qid)).scalar():
            continue
        point = conn.exec_driver_sql("SELECT min(id) FROM knowledge_points WHERE name=?", (name,)).scalar()
        if point is None:
            point = conn.exec_driver_sql("INSERT INTO knowledge_points(name) VALUES(?)", (name,)).lastrowid
        conn.exec_driver_sql("INSERT INTO question_knowledge_points VALUES(?,?)", (qid, point))


def downgrade():
    op.drop_column("practice_records", "answered_at")
    op.drop_column("practice_records", "answer")
    op.drop_column("review_tasks", "review_wrong_answer")
    op.drop_column("review_tasks", "review_wrong_at")
