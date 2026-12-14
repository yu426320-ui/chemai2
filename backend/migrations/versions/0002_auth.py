"""增加账号、班级及停用时的凭证撤销。"""

import sqlalchemy as sa
from alembic import op

revision = "0002_auth"
down_revision = "0001_questions"


def upgrade():
    unexpected = op.get_bind().scalar(sa.text(
        "SELECT created_by FROM questions WHERE created_by <> 1 LIMIT 1"
    ))
    if unexpected is not None:
        raise RuntimeError(f"旧题存在非预期创建者 {unexpected}，请先核实归属")

    op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("username", sa.String, nullable=False, unique=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("password_hash", sa.String, nullable=False),
        sa.Column("role", sa.String, nullable=False),
        sa.Column("class_id", sa.Integer, sa.ForeignKey("classes.id")),
        sa.Column("is_active", sa.Boolean(create_constraint=True), nullable=False, server_default="1"),
        sa.Column("auth_version", sa.Integer, nullable=False, server_default="0"),
        sa.CheckConstraint("role IN ('teacher', 'student', 'admin')"),
        sa.CheckConstraint("(role = 'student') = (class_id IS NOT NULL)"),
    )
    op.create_table(
        "classes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("teacher_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
    )
    for action in ("INSERT", "UPDATE OF teacher_id"):
        op.execute(f"""
            CREATE TRIGGER check_teacher_{action.split()[0]} BEFORE {action} ON classes
            WHEN NOT EXISTS (SELECT 1 FROM users WHERE id = NEW.teacher_id AND role = 'teacher')
            BEGIN
                SELECT RAISE(ABORT, '班主任必须是老师');
            END
        """)
    op.execute("""
        CREATE TRIGGER revoke_on_disable AFTER UPDATE OF is_active ON users
        WHEN OLD.is_active = 1 AND NEW.is_active = 0
        BEGIN
            UPDATE users SET auth_version = OLD.auth_version + 1 WHERE id = NEW.id;
        END
    """)


def downgrade():
    # 先解除循环外键。SQLite 会随表删除所属触发器。
    op.execute("DELETE FROM users WHERE role = 'student'")
    op.drop_table("classes")
    op.drop_table("users")
