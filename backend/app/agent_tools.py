import json
import re
from typing import Annotated, Literal

from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert

from . import database as db, exams, knowledge, practice, reports, reviews, schedule
from .auth import visible_classes

Count = Annotated[int, Field(strict=True, ge=1, le=20)]
Id = Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)]
HINTS = {
    "search_questions": "正在搜题", "find_point": "正在匹配知识点", "profile": "正在查你的学习情况",
    "knowledge_map": "正在查知识地图", "explain_mistake": "正在查你的错题", "due_reviews": "正在查到期复习",
    "assign_practice": "正在为你选题", "add_review": "正在加入复习", "exam_result": "正在查考试结果",
    "class_summary": "正在查班级概况",
}


class ClassSummaryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    count: Count = 5


def match_point(nodes, name):
    name = name.strip().casefold()
    if not name:
        return None
    matches = []
    for node in nodes.values():
        for label in [node["name"], *node["aliases"]]:
            text = label.casefold()
            if text and (name in text or (len(text) >= 2 and text in name)):
                matches.append((abs(len(name) - len(text)), node["id"]))
    return nodes[min(matches)[1]] if matches else None


def requested_review(message):
    # 写操作只接受本轮明确指定的一道题，拒绝否定、转述和代办。
    match = re.fullmatch(
        r"\s*(?:请)?(?:帮我|给我)?(?:把|将)?(?:题号|第|题)\s*(\d{1,18})\s*(?:道)?题?"
        r"(?:帮我)?(?:添加到|加入|加到|加进|加|放入)复习(?:任务|计划|清单)?[。！!]?\s*"
        r"|\s*(?:请)?(?:帮我)?(?:加入复习|加复习)\s*(?:题号|第|题)\s*(\d{1,18})\s*(?:道)?题?[。！!]?\s*", message)
    return int(match[1] or match[2]) if match else None


def encode(data):
    return json.dumps(data, ensure_ascii=False, default=str, separators=(",", ":"))


class LimitedRows(list):
    """保留列表接口，同时向模型报告未返回的条数。"""

    def __init__(self, rows, remaining):
        super().__init__(rows)
        self.remaining = remaining


def limited(conn, query, count, offset=0):
    rows = conn.execute(query.add_columns(func.count().over().label("_total")).offset(offset).limit(count)).mappings()
    items = [dict(row) for row in rows]
    total = 0
    for item in items:
        total = item.pop("_total")
    return LimitedRows(items, max(0, total - offset - len(items)))


def bounded(data, remaining):
    if isinstance(data, list):
        data = {"items": data, **({"remaining": data.remaining} if getattr(data, "remaining", 0) else {})}
    raw = encode(data)
    if len(raw.encode()) <= remaining:
        return raw
    trimmed = {"省略": True}
    if isinstance(data, dict):
        omitted = data.get("remaining", 0) + sum(len(v) for v in data.values() if isinstance(v, list))
        if omitted and len(encode({"省略": True, "remaining": omitted}).encode()) <= remaining:
            trimmed["remaining"] = omitted
        for key, value in data.items():
            if key == "remaining":
                continue
            if isinstance(value, list):
                trimmed[key] = []
                if len(encode(trimmed).encode()) > remaining:
                    del trimmed[key]
                    continue
                for item in value:
                    trimmed[key].append(item)
                    if len(encode(trimmed).encode()) > remaining:
                        trimmed[key].pop()
                        break
                    if "remaining" in trimmed:
                        trimmed["remaining"] -= 1
            else:
                trimmed[key] = value
            if len(encode(trimmed).encode()) > remaining:
                del trimmed[key]
    raw = encode(trimmed)
    return raw if len(raw.encode()) <= remaining else ""


def evaluation_facts(name, data):
    """评测只核对查询依据，不复制题干、答案或学生资料。"""
    if name in ("find_point", "explain_mistake"):
        return {"id": data["id"]}
    if name == "knowledge_map":
        return {"parent": data["parent"], "children": data["children"]}
    if name in ("search_questions", "assign_practice", "due_reviews"):
        key = "question_id" if name == "due_reviews" else "id"
        return {"ids": [item[key] for item in data]}
    if name == "exam_result":
        return {"wrong": [q["id"] for q in data["questions"] if not q["is_correct"]]}
    return {}


def tools_for(user, message):
    """每轮仅绑定已认证用户。模型看不到身份参数。"""
    q, t = db.questions.c, db.attempts.c
    links = db.question_knowledge_points.c

    @tool
    def find_point(name: str):
        """按名称或别名找知识点。先匹配再用返回的正式编号搜题或练习，未找到时不要猜测。"""
        with db.engine.connect() as conn:
            node = match_point(knowledge.tree(conn), name)
            return {"id": node["id"], "name": node["name"]} if node else None

    @tool
    def knowledge_map(point_id: Id, count: Count = 5):
        """用正式知识点编号查上级和下级名称，解释先后关系，不用于查题。"""
        with db.engine.connect() as conn:
            nodes = knowledge.tree(conn)
            if node := nodes.get(point_id):
                parent = nodes.get(node["parent_id"])
                return {"parent": parent and parent["name"],
                        "remaining": max(0, len(node["children"]) - count),
                        "children": [c["name"] for c in node["children"][:count]]}

    @tool
    def search_questions(point_id: Id | None = None, difficulty: Literal[1, 2, 3] | None = None, count: Count = 5):
        """按正式知识点编号、难度搜已通过的题，给出题号供练习，不给答案。"""
        query = practice.candidates(point_id).with_only_columns(q.id, q.content, q.type, q.difficulty)
        if user.role == "teacher":
            query = query.where(q.created_by == user.id)
        if difficulty:
            query = query.where(q.difficulty == difficulty)
        with db.engine.connect() as conn:
            return limited(conn, query.order_by(q.created_at.desc(), q.id.desc()), count)

    @tool
    def profile():
        """现查本人弱项前三、最近五次成绩及截至今天到期的复习题数，不含未来任务。"""
        with db.engine.connect() as conn:
            scores, due, weak = reports.profile(conn, user.id)
            level = reports.mastery(conn, user.id)
            return {"mastery": level or 0, "has_data": level is not None, "weak_points": [dict(p) for p in weak], "recent_scores": [s.score for s in scores],
                    "due_review_count": due}

    @tool
    def explain_mistake(question_id: Id):
        """只讲解本人已答错的题，说明错因、思路并推荐同类题，禁止考试中使用。"""
        with db.engine.connect() as conn:
            active = select(t.id).join_from(db.attempts, db.paper_questions,
                t.paper_id == db.paper_questions.c.paper_id).where(
                t.student_id == user.id, t.status == "in_progress", db.paper_questions.c.question_id == question_id)
            if conn.scalar(active):
                return "考试进行中，不能讲解"
            rows = exams.review_history(conn, user.id, question_id)
            if rows and (rows[0]["answer"] or "").strip():
                item = rows[0]
                points = select(links.knowledge_point_id).where(links.question_id == question_id)
                similar = conn.scalar(select(q.id).join(db.question_knowledge_points).where(
                    q.review_status == "approved", q.id != question_id, links.knowledge_point_id.in_(points)).limit(1))
                return {**{k: item[k] for k in ("id", "content", "options", "answer", "correct_answer", "analysis")},
                        "similar_id": similar}

    @tool
    def due_reviews(count: Count = 5):
        """查本人今天和逾期的复习任务，按最早到期排序，不能查询历史或更改任务。"""
        with db.engine.connect() as conn:
            return limited(conn, reviews.due_query(user.id), count)

    @tool
    def assign_practice(point_id: Id | None = None, count: Count = 5):
        """按弱项或指定知识点选一组练习题，告知题号，不提交答案或写练习记录。"""
        with db.engine.connect() as conn:
            target, recent = practice.progress(conn, user.id)
            ids = [point_id] if point_id else [p.knowledge_point_id for p in reviews.ranked_points(conn, user.id)]
            chosen = {}
            for point in ids or [None]:
                while len(chosen) < count:
                    row = practice.choose(conn, point, target if ids else 2, recent, list(chosen))
                    if not row:
                        break
                    chosen[row.id] = {k: row[k] for k in ("id", "content", "difficulty")}
            return list(chosen.values())

    @tool
    def add_review(question_id: Id):
        """只有学生本轮明确要求把指定题号加入复习时才写本人任务，报告实际日期，不能替他人添加。"""
        if requested_review(message) != question_id:
            return "请明确说“把第1题加入复习”，并换成需要的题号"
        r = db.review_tasks.c
        with exams.write_transaction() as conn:
            if not conn.scalar(select(q.id).where(q.id == question_id, q.review_status == "approved")):
                return None
            due = schedule.next_due(reviews.now_utc(), 0)
            stmt = insert(db.review_tasks).values(student_id=user.id, question_id=question_id, level=0, due_at=due)
            conn.execute(stmt.on_conflict_do_update(index_elements=[r.student_id, r.question_id],
                                                    set_={"due_at": due}, where=r.due_at > due))
            date = conn.scalar(select(r.due_at).where(r.student_id == user.id, r.question_id == question_id))
            return {"question_id": question_id, "due_at": date.replace(tzinfo=reviews.UTC).astimezone(reviews.BEIJING).isoformat()} if date else "已完成复习"

    @tool
    def exam_result(attempt_id: Id | None = None, count: Count = 5,
                    offset: Annotated[int, Field(strict=True, ge=0, lt=2**63)] = 0):
        """指定答卷编号或查最近可见已判分答卷，仅看总分和逐题对错。remaining 为剩余题数，offset 跳过已读题，按卷内顺序继续查。"""
        query = select(t.id, t.score).where(t.id.in_(exams.visible_attempts(user)), t.status == "graded")
        if attempt_id:
            query = query.where(t.id == attempt_id)
        with db.engine.connect() as conn:
            row = conn.execute(query.order_by(t.graded_at.desc(), t.id.desc()).limit(1)).first()
            if row:
                items = exams.question_results().with_only_columns(q.id, db.attempt_answers.c.is_correct).where(
                    t.id == row.id, t.id.in_(exams.visible_attempts(user)), t.status == "graded")
                batch = limited(conn, items.order_by(db.paper_questions.c.position), count, offset)
                return {"score": row.score, "questions": batch, "remaining": batch.remaining}

    @tool(args_schema=ClassSummaryArgs)
    def class_summary(count: Count = 5):
        """按当前老师的任教班级分别列出人数和知识点错误率，不提供学生名单。"""
        with db.engine.connect() as conn:
            conn.exec_driver_sql("BEGIN")
            classes = visible_classes(user).order_by(db.classes.c.id)
            class_total = conn.scalar(select(func.count()).select_from(classes.subquery()))
            summaries = []
            for group in conn.execute(classes.limit(count)):
                total = conn.scalar(exams.roster(conn, group.id, user).with_only_columns(func.count()))
                points = reports.class_points(group.id).subquery()
                query = select(points.c.name, points.c.error_rate).order_by(points.c.error_rate.desc())
                batch = limited(conn, query, count)
                summaries.append({"name": group.name, "student_total": total,
                                  "points": batch, **({"remaining": batch.remaining} if batch.remaining else {})})
            return LimitedRows(summaries, class_total - len(summaries))

    shared = [search_questions, find_point, knowledge_map, exam_result]
    if user.role == "student":
        return shared + [profile, explain_mistake, due_reviews, assign_practice, add_review]
    return shared + [class_summary] if user.role == "teacher" else []
