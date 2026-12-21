import pytest

from test_exams import api

pytestmark = pytest.mark.anyio
ROOT = "/knowledge-points"


async def test_tree(api, db):
    with db.begin() as conn:
        conn.exec_driver_sql("DELETE FROM question_knowledge_points")
        conn.exec_driver_sql("DELETE FROM knowledge_points")
    assert await api(ROOT) == []
    for who, code in [(None, 401), ("student01", 403)]:
        await api(ROOT, who=who, status=code)
        await api(ROOT, {"name": "甲"}, who=who, status=code)
        await api(ROOT + "/1/merge", {"target_id": 2}, who=who, status=code)
    a = await api(ROOT, {"name": " 甲 "}, status=201)
    b = await api(ROOT, {"name": "乙"}, status=201, who="admin01")
    c = await api(ROOT, {"name": "丙", "aliases": [" X ", "X", "", "丙"], "parent_id": a["id"]}, status=201)
    assert a["name"] == "甲" and c["aliases"] == ["X"]
    await api(ROOT, {"name": " "}, status=422)
    await api(ROOT, {"name": "甲"}, status=409)
    await api(ROOT, {"name": "丁", "parent_id": 99}, status=404)
    await api(ROOT, {"name": "丁", "parent_id": c["id"]}, status=409)
    assert await api(ROOT, who="other") == [dict(a, children=[c]), b]


async def test_merge(api, db):
    for name, parent in [("甲", 1), ("乙", 2), ("丙", None)]:
        await api(ROOT, {"name": name, "parent_id": parent}, status=201)
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        sql("""UPDATE knowledge_points SET aliases='["共同"]' WHERE id IN (1,2)""")
        sql("INSERT INTO question_knowledge_points(question_id,knowledge_point_id) VALUES(1,2),(1,5)")
        sql("UPDATE question_knowledge_points SET weight=1.5 WHERE knowledge_point_id=1")
        sql("UPDATE questions SET review_status='approved' WHERE id=1")
        sql("CREATE TRIGGER fail BEFORE DELETE ON knowledge_points BEGIN SELECT RAISE(ABORT,'fail'); END")
    before = await api(ROOT)
    for source, target, code in [(1, 1, 409), (1, 3, 400), (1, 4, 409), (1, 99, 404), (1, 2, 500)]:
        await api(f"{ROOT}/{source}/merge", {"target_id": target}, status=code)
        assert await api(ROOT) == before
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        assert sql("SELECT question_id,knowledge_point_id FROM question_knowledge_points ORDER BY 1,2").all() == [(1,1),(1,2),(1,5),(2,1),(3,2)]
        assert sql("SELECT weight FROM question_knowledge_points WHERE knowledge_point_id=2 AND question_id=1").scalar() == 1
        sql("DROP TRIGGER fail")
    result = await api(ROOT + "/1/merge", {"target_id": 2}, who="admin01")
    assert result["aliases"] == ["共同", "氧化还原"]
    assert [(n["id"], n["parent_id"]) for n in result["children"]] == [(3, 2), (4, 2)]
    assert await api(ROOT) == [result, before[2]]
    await api(ROOT + "/1/merge", {"target_id": 2}, status=404)
    with db.connect() as conn:
        sql = conn.exec_driver_sql
        assert sql("SELECT question_id,knowledge_point_id FROM question_knowledge_points ORDER BY 1,2").all() == [(1,2),(1,5),(2,2),(3,2)]
        assert sql("SELECT weight FROM question_knowledge_points WHERE knowledge_point_id=2 ORDER BY question_id").all() == [
            (1.5,), (1.5,), (1.0,)
        ]
        assert sql("SELECT review_status FROM questions WHERE id=1").scalar() == "approved"
    assert (await api(ROOT + "/3/merge", {"target_id": 2}))["parent_id"] is None


async def test_retired_id_cannot_classify_another_point(api):
    await api(ROOT + "/2/merge", {"target_id": 1})
    created = await api(ROOT, {"name": "电化学"}, status=201)
    assert created["id"] > 2
    await api("/questions/2", {"knowledge_point_ids": [2]}, method="PATCH", status=422)


@pytest.mark.parametrize("db", ["0008_review_retries"], indirect=True)
async def test_upgrade_classify_merge_report(api, db):
    from alembic import command
    from test_migration import config

    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO practice_records(student_id,question_id,is_correct) VALUES(3,2,0),(3,2,1)")
    command.upgrade(config, "head")
    path = "/reports/weak-points"
    before = await api(path, who="student01")
    assert len(before) == 1 and before[0]["knowledge_point_id"] == 1
    await api("/questions/2", {"knowledge_point_ids": [1, 2]}, method="PATCH")
    assert len(await api(path, who="student01")) == 2
    await api(ROOT + "/1/merge", {"target_id": 2})
    assert await api(path, who="student01") == [
        dict(knowledge_point_id=2, name="氧化还原反应", answer_count=2, wrong_count=1, error_rate=0.5)
    ]


async def test_merge_preserves_larger_weight(api, db):
    with db.begin() as conn:
        sql = conn.exec_driver_sql
        sql("DELETE FROM question_knowledge_points")
        sql("INSERT INTO question_knowledge_points(question_id, knowledge_point_id, weight) VALUES "
            "(1,1,0.9),(1,2,0.2),(2,1,0.3),(2,2,0.8),(3,1,0.6),(3,2,0.6)")
    await api(ROOT + "/1/merge", {"target_id": 2})
    with db.connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT question_id, knowledge_point_id, weight FROM question_knowledge_points ORDER BY question_id"
        ).all() == [(1, 2, 0.9), (2, 2, 0.8), (3, 2, 0.6)]
    await api("/questions/2", {"knowledge_point_ids": [2]}, method="PATCH")
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT weight FROM question_knowledge_points WHERE question_id=2").scalar() == 0.8
