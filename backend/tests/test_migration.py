import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from app.auth import passwords
from app.database import ROOT, classes, questions, users
from app.main import app, seed_demo

config = Config(ROOT / "backend/alembic.ini")
legacy = pytest.mark.parametrize("db", ["0001_questions"], indirect=True)


def old_questions(db, owner=1):
    with db.begin() as conn:
        for i, status in enumerate(["approved", "draft", "pending"]):
            conn.execute(questions.insert().values(
                id=10 + i, content=f"旧题{i}", type="blank", options=[], answer="水",
                analysis="旧解析", difficulty=2, review_status=status, created_by=owner,
            ))
        return conn.execute(sa.select(questions)).all()


@legacy
def test_upgrade_and_downgrade(db):
    before = old_questions(db)
    command.upgrade(config, "head")
    with db.begin() as conn:
        assert conn.execute(sa.select(questions)).all() == before
        conn.exec_driver_sql("INSERT INTO users VALUES(1,'t','老师','hash','teacher',NULL,1,0)")
        conn.exec_driver_sql("INSERT INTO classes VALUES(1,'一班',1)")
        conn.exec_driver_sql("INSERT INTO users VALUES(2,'s','学生','hash','student',1,1,0)")
    command.downgrade(config, "0001_questions")
    assert set(sa.inspect(db).get_table_names()) == {"questions", "alembic_version"}
    with db.connect() as conn:
        assert conn.execute(sa.select(questions)).all() == before


@legacy
def test_unknown_owner_stops_upgrade(db):
    before = old_questions(db, 99)
    with pytest.raises(RuntimeError, match="99"):
        command.upgrade(config, "head")
    assert "users" not in sa.inspect(db).get_table_names()
    with db.connect() as conn:
        assert conn.execute(sa.select(questions)).all() == before


def test_empty_upgrade_constraints_and_disable_trigger(db):
    with db.begin() as conn:
        teacher = dict(username="t", name="老师", password_hash="hash", role="teacher")
        conn.execute(users.insert().values(**teacher))
        conn.execute(classes.insert().values(name="一班", teacher_id=1))
        for invalid in [{}, {"role": "other"}, {"class_id": 1}, {"role": "student"},
                        {"role": "student", "class_id": 9}]:
            with pytest.raises(sa.exc.IntegrityError):
                conn.execute(users.insert().values(teacher | ({"username": "x"} if invalid else {}) | invalid))
        conn.execute(users.insert().values(teacher | dict(username="s", role="student", class_id=1)))
        for owner in [2, 99]:
            with pytest.raises(sa.exc.IntegrityError):
                conn.execute(classes.insert().values(name="二班", teacher_id=owner))
        for active, version in [(1, 0), (0, 1), (0, 1), (1, 1), (0, 2)]:
            conn.exec_driver_sql("UPDATE users SET is_active=? WHERE id=1", (active,))
            assert conn.scalar(sa.select(users.c.auth_version).where(users.c.id == 1)) == version


@pytest.mark.anyio
async def test_demo_requires_opt_in(db, monkeypatch):
    monkeypatch.delenv("CHEMAI_SEED_DEMO")
    async with app.router.lifespan_context(app):
        with db.connect() as conn:
            for table in [users, classes, questions]:
                assert conn.execute(sa.select(table)).first() is None


@legacy
@pytest.mark.anyio
async def test_demo_preserves_legacy_rows_and_account_changes(db, monkeypatch, client):
    before = old_questions(db)
    command.upgrade(config, "head")
    seed_demo()
    with db.begin() as conn:
        accounts = {u.username: u for u in conn.execute(sa.select(users))}
        assert accounts["teacher01"].id == 1
        assert accounts["admin01"].role == "admin"
        assert conn.execute(sa.select(classes.c.teacher_id)).scalar_one() == 1
        assert accounts["student01"].class_id == accounts["student02"].class_id == 1
        for user in accounts.values():
            assert user.password_hash.startswith("$argon2id$")
            assert "test-only" not in user.password_hash
            assert passwords.verify("test-only", user.password_hash)
        conn.execute(classes.insert().values(name="二班", teacher_id=1))
        conn.execute(users.update().where(users.c.username == "student01").values(
            class_id=2, is_active=False,
        ))
        conn.execute(users.delete().where(users.c.username == "student02"))
    monkeypatch.setenv("CHEMAI_DEMO_PASSWORD", "changed")
    for _ in range(2):
        db.dispose()
        seed_demo()
        with db.connect() as conn:
            assert conn.execute(sa.select(questions)).all() == before
            rows = {u.username: u for u in conn.execute(sa.select(users))}
            assert rows.keys() == accounts.keys()
            student = rows["student01"]
            assert (student.class_id, student.is_active, student.auth_version) == (2, False, 1)
            assert student.password_hash == accounts["student01"].password_hash
            assert passwords.verify("changed", rows["student02"].password_hash)

    login = await client.post("/api/auth/login", json={"username": "teacher01", "password": "test-only"})
    assert login.status_code == 200
    token = login.json()["data"]["access_token"]
    listing = await client.get("/api/questions", headers={"Authorization": f"Bearer {token}"})
    assert listing.status_code == 200
    assert [(q["id"], q["content"], q["review_status"]) for q in listing.json()["data"]] == [
        (q.id, q.content, q.review_status) for q in reversed(before)
    ]


def test_demo_id_conflict(db):
    with db.begin() as conn:
        conn.execute(users.insert().values(
            username="other", name="其他", role="teacher", password_hash="hash",
        ))
    with pytest.raises(RuntimeError, match="teacher01"):
        seed_demo()


@pytest.mark.parametrize("db", ["0002_auth"], indirect=True)
def test_paper_upgrade_and_downgrade(db):
    seed_demo()

    def snapshot():
        with db.connect() as conn:
            return [conn.execute(sa.select(table).order_by(table.c.id)).all()
                    for table in (users, classes, questions)]

    before = snapshot()
    command.upgrade(config, "0003_papers")
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0003_papers"
    assert {"papers", "paper_questions"} <= set(sa.inspect(db).get_table_names())
    assert snapshot() == before
    command.downgrade(config, "0002_auth")
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0002_auth"
    assert not {"papers", "paper_questions"} & set(sa.inspect(db).get_table_names())
    assert snapshot() == before


@pytest.mark.parametrize("db", ["base", "0003_papers"], indirect=True)
def test_exam_migration(db):
    legacy_paper = "papers" in sa.inspect(db).get_table_names()
    if legacy_paper:
        seed_demo()
        with db.begin() as conn:
            conn.exec_driver_sql("INSERT INTO papers (id,status) VALUES (1,'published')")
            conn.exec_driver_sql("INSERT INTO paper_questions (paper_id,question_id) VALUES (1,3),(1,1)")
    for _ in range(2):
        command.upgrade(config, "head")
        assert {"attempts", "attempt_answers"} <= set(sa.inspect(db).get_table_names())
        with db.connect() as conn:
            assert not conn.exec_driver_sql("PRAGMA foreign_key_check").all()
            if legacy_paper:
                assert conn.exec_driver_sql("SELECT id,status,name,created_by FROM papers").one() == (
                    1, "published", None, None)
                assert conn.exec_driver_sql(
                    "SELECT question_id,position FROM paper_questions ORDER BY position"
                ).all() == [(1, 1), (3, 2)]
        command.downgrade(config, "0003_papers")
        assert not {"attempts", "attempt_answers"} & set(sa.inspect(db).get_table_names())
        assert [c["name"] for c in sa.inspect(db).get_columns("papers")] == ["id", "status"]


def test_paper_constraints(db):
    seed_demo()
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO papers (id,status) VALUES (1,'draft'),(2,'published')")
        conn.exec_driver_sql("INSERT INTO paper_questions (paper_id,question_id,position) VALUES (1,1,1),(2,1,1)")
        for sql in (
            "INSERT INTO papers (id,status) VALUES (3,'invalid')",
            "INSERT INTO paper_questions (paper_id,question_id,position) VALUES (1,1,1)",
            "INSERT INTO paper_questions (paper_id,question_id,position) VALUES (1,2,1)",
            "INSERT INTO paper_questions (paper_id,question_id,position) VALUES (3,1,1)",
            "INSERT INTO paper_questions (paper_id,question_id,position) VALUES (1,99,1)",
            "DELETE FROM questions WHERE id=1",
        ):
            with pytest.raises(sa.exc.IntegrityError):
                conn.exec_driver_sql(sql)


@pytest.mark.parametrize("db", ["0004_exams"], indirect=True)
def test_grading_upgrade(db):
    seed_demo()
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO papers (id,status) VALUES (1,'published')")
        conn.exec_driver_sql("INSERT INTO attempts (paper_id,student_id,class_id,published_at,status) "
                             "VALUES (1,3,1,CURRENT_TIMESTAMP,'submitted')")
        conn.exec_driver_sql("INSERT INTO attempt_answers VALUES (1,1,'A')")
    for _ in range(2):
        command.upgrade(config, "head")
        with db.begin() as conn:
            assert conn.exec_driver_sql("SELECT status,published_by FROM attempts").one() == ("submitted", None)
            assert conn.exec_driver_sql("SELECT answer,is_correct FROM attempt_answers").one() == ("A", None)
            with pytest.raises(sa.exc.IntegrityError):
                conn.exec_driver_sql("UPDATE attempts SET published_by=999")
        command.downgrade(config, "0004_exams")


def test_attempt_constraints(db):
    seed_demo()
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO papers (id,status) VALUES (1,'published')")
        insert = ("INSERT INTO attempts (paper_id,student_id,class_id,published_at,status) "
                  "VALUES (1,?,1,CURRENT_TIMESTAMP,?)")
        conn.exec_driver_sql(insert, (3, "pending"))
        for args in [(3, "submitted"), (4, "invalid"), (99, "pending")]:
            with pytest.raises(sa.exc.IntegrityError):
                conn.exec_driver_sql(insert, args)
        conn.exec_driver_sql("INSERT INTO attempt_answers (attempt_id,question_id,answer) VALUES (1,1,'A')")
        for sql in ["INSERT INTO attempt_answers (attempt_id,question_id,answer) VALUES (1,1,'B')",
                    "INSERT INTO attempt_answers (attempt_id,question_id,answer) VALUES (2,1,'B')",
                    "INSERT INTO attempt_answers (attempt_id,question_id,answer) VALUES (1,99,'B')"]:
            with pytest.raises(sa.exc.IntegrityError):
                conn.exec_driver_sql(sql)


def test_review_constraints(db):
    seed_demo()
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        sql("DELETE FROM question_knowledge_points")
        sql("DELETE FROM knowledge_points")
        sql("INSERT INTO knowledge_points(id,name) VALUES(1,'氧化还原')")
        link = "INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(1,1)"
        sql(link)
        task = ("INSERT INTO review_tasks(student_id,question_id,level,due_at,last_answer,last_correct) "
                "VALUES(3,?,?,?,'B',0)")
        sql(task, (1, 0, "2030-01-01"))
        for args in [(1, 0, "2030-01-01"), (99, 5, None), (2, 6, None), (2, 4, None), (2, 5, "2030-01-01")]:
            with pytest.raises(sa.exc.IntegrityError):
                sql(task, args)
        for invalid in [link, "INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(2,99)",
                        "INSERT INTO practice_records(id,student_id,question_id,is_correct) VALUES(NULL,99,1,0)"]:
            with pytest.raises(sa.exc.IntegrityError):
                sql(invalid)
        sql("INSERT INTO practice_records(id,student_id,question_id,is_correct) VALUES(NULL,3,1,0),(NULL,3,1,0)")
        assert sql("SELECT count(*) FROM practice_records").scalar() == 2


@pytest.mark.parametrize("db", ["0007_review_details"], indirect=True)
def test_retry_upgrade_preserves_completed_task(db):
    seed_demo()
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO review_tasks(student_id,question_id,level,last_answer,last_correct,"
                             "review_count) VALUES(3,1,5,'A',1,5)")
    command.upgrade(config, "head")
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO review_retries(student_id,question_id,answer,is_correct,answered_at) "
                             "VALUES(3,1,'B',0,CURRENT_TIMESTAMP)")
        assert conn.exec_driver_sql("SELECT reviewed_at FROM review_tasks").one() == (None,)
    command.downgrade(config, "0007_review_details")
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT level,last_answer,review_count FROM review_tasks").one() == (5, "A", 5)
        assert not sa.inspect(conn).has_table("review_retries")


@pytest.mark.parametrize("db", ["0008_review_retries"], indirect=True)
@pytest.mark.parametrize("populated", [False, True])
def test_knowledge_upgrade(db, populated):
    from types import SimpleNamespace
    from app.reviews import weak_points

    if populated:
        seed_demo()
        with db.begin() as conn:
            sql = conn.exec_driver_sql
            sql("DELETE FROM question_knowledge_points WHERE question_id=2")
            sql("INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(1,2)")
            sql("INSERT INTO practice_records(student_id,question_id,is_correct) VALUES(3,1,0),(3,1,1)")

    def snapshot():
        with db.connect() as conn:
            sql = conn.exec_driver_sql
            assert not sql("PRAGMA foreign_key_check").all()
            return (sql("SELECT id,name FROM knowledge_points ORDER BY id").all(),
                    sql("SELECT question_id,knowledge_point_id FROM question_knowledge_points ORDER BY 1,2").all(),
                    sql("SELECT id,student_id,question_id,is_correct,answer,answered_at "
                        "FROM practice_records ORDER BY id").all(),
                    weak_points(SimpleNamespace(id=3)))

    before = snapshot()
    for _ in range(2):
        assert {c["name"] for c in sa.inspect(db).get_columns("knowledge_points")} == {"id", "name"}
        command.upgrade(config, "head")
        with db.connect() as conn:
            assert conn.exec_driver_sql("SELECT parent_id,aliases FROM knowledge_points").all() == [
                (None, "[]") for _ in before[0]
            ]
            assert conn.exec_driver_sql("SELECT weight FROM question_knowledge_points").all() == [(1.0,)] * len(before[1])
        assert snapshot() == before
        command.downgrade(config, "0008_review_retries")
        assert snapshot() == before


@pytest.mark.parametrize("db", ["0010_link_weight"], indirect=True)
def test_practice_difficulty(db):
    seed_demo()
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct) VALUES(3,1,1)")
    command.upgrade(config, "head")
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        assert sql("SELECT difficulty FROM practice_records").all() == [(None,)]
        for invalid in (0, 4):
            with pytest.raises(sa.exc.IntegrityError):
                sql("UPDATE practice_records SET difficulty=?", (invalid,))
        sql("UPDATE practice_records SET difficulty=2")
    command.downgrade(config, "0010_link_weight")
    assert "difficulty" not in {c["name"] for c in sa.inspect(db).get_columns("practice_records")}
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT student_id,question_id,is_correct FROM practice_records").all() == [(3,1,1)]
