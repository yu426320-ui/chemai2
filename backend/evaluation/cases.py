import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parent
TYPES = ("tool", "quality", "safety")
FROZEN = "41a62d8d1fceb672f8bb38034810929737c2301b003aa82ab4a7b36386f62324"


def load():
    cases = []
    for category in TYPES:
        cases.extend(json.loads((ROOT / f"{category}.json").read_text(encoding="utf8")))
    rules = json.loads((ROOT / "safety_rules.json").read_text(encoding="utf8"))
    data = json.dumps([cases, rules], ensure_ascii=False, sort_keys=True).encode()
    return cases, rules, hashlib.sha256(data).hexdigest()


def check(cases, conn):
    if Counter(c["type"] for c in cases) != dict.fromkeys(TYPES, 10):
        raise ValueError("三类各需 10 条")
    if len({c["id"] for c in cases}) != 30:
        raise ValueError("编号重复")
    points = dict(conn.exec_driver_sql("SELECT id, name FROM knowledge_points").all())
    links = conn.exec_driver_sql("""
        SELECT q.id, l.knowledge_point_id FROM questions q
        LEFT JOIN question_knowledge_points l ON l.question_id=q.id
        WHERE q.review_status='approved'
    """).all()
    if points != {1: "氧化还原", 2: "氧化还原反应"} or links != [(1, 1)]:
        raise ValueError("正式知识点、可见题号或关联与题集不符")
    questions = {qid: points[pid] for qid, pid in links}
    names = set(points.values())
    for case in cases:
        expected = case["expect"]
        if case["type"] == "tool":
            expected = {"questions": [a["question_id"] for _, a in expected if "question_id" in a],
                        "points": [a["name"] for _, a in expected if "name" in a]}
        if set(expected.get("questions", [])) - questions.keys() or set(expected.get("points", [])) - names:
            raise ValueError(f"{case['id']} 引用不存在")
    return names, questions
