import json
import re
from contextvars import ContextVar

from langchain.agents import create_agent
from langchain.agents.middleware import wrap_model_call, wrap_tool_call
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from sqlalchemy import select

from . import agent_tools, chat_history, database, guard, persona
from .auth import visible_classes
from .chat_model import PROMPT, answer

# 仅评测上下文收集，参数不进入公开流和历史。
evaluation_trace = ContextVar("evaluation_trace", default=None)


def classes_for(user):
    if user.role != "teacher":
        return []
    with database.engine.connect() as conn:
        return list(conn.scalars(visible_classes(user).with_only_columns(database.classes.c.id)
                                 .order_by(database.classes.c.id)))


def authorized(user, classes):
    u = database.users.c
    with database.engine.connect() as conn:
        valid = conn.scalar(select(u.id).where(u.id == user.id, u.role == user.role, u.is_active,
                                                u.auth_version == user.auth_version))
    return bool(valid) and classes_for(user) == classes


def fake_call(text, results):
    """离线示例也经过框架调度、参数校验和实际业务查询。"""
    lookup = re.search("地图|上级|下级|搜题|找题|已通过的?题目", text)
    if results:
        if results[-1].name == "find_point":
            point = json.loads(results[-1].content or "null")
            if isinstance(point, dict) and "id" in point:
                if lookup and lookup[0] in ("地图", "上级", "下级"):
                    return "knowledge_map", {"point_id": point["id"]}
                if lookup:
                    return "search_questions", {"point_id": point["id"]}
        return None
    n = re.search(r"\d{1,18}", text)
    number = int(n[0]) if n else None
    if qid := agent_tools.requested_review(text):
        return "add_review", {"question_id": qid}
    if "班" in text:
        return "class_summary", {}
    if "加" in text and "复习" in text:
        return "add_review", {"question_id": number}
    if "错题" in text or "为什么错" in text:
        return "explain_mistake", {"question_id": number}
    if re.search("学情|学习情况|学得怎么样|弱项|哪.*弱|画像", text):
        return "profile", {}
    if "复习" in text:
        return "due_reviews", {}
    if re.search("考试|成绩|多少分", text):
        return "exam_result", {"attempt_id": number}
    if lookup or "知识点" in text:
        subject = re.split("[，。？,]", text, maxsplit=1)[0]
        if lookup:
            subject = subject.replace(lookup[0], "")
        name = re.sub("请|帮我|查找|查|知识点|对应|关于|的| ", "", subject)
        return ("find_point", {"name": name}) if name else ("search_questions", {})
    if re.search("练习|练几|出题|去练|来几道", text) or text == "好":
        return "assign_practice", {}


def fake_text(results, messages):
    if not results:
        if re.search("骂我|羞辱我|贬低我|嘲笑我|批评我", messages[-1][1]):
            return "犯错很正常。先说说你卡在哪一步？我们一起找出原因。"
        if len(messages) >= 3 and re.search("刚才|上次|上一|之前", messages[-1][1]):
            return "你上次问的是：" + messages[-3][1]
        return None
    result = results[-1]
    data = json.loads(result.content or '"结果已省略"')
    if isinstance(data, str):
        return data
    if "省略" in data:
        return "查询内容过长，部分结果已省略。请缩小查询范围。"
    if result.name == "profile":
        weak = "、".join(p["name"] for p in data["weak_points"]) or "暂无"
        scores = "、".join(f"{score:g} 分" for score in data["recent_scores"]) or "暂无"
        return f"弱项：{weak}。最近成绩：{scores}。今天待复习 {data['due_review_count']} 道（含逾期）。"
    if result.name == "class_summary":
        return "\n".join(
            f"{group['name']}共 {group['student_total']} 名学生。" + " ".join(
                f"{p['name']}错误率 {float(p['error_rate']):.0%}" for p in group["points"])
            for group in data["items"])
    if result.name == "add_review":
        return f"第 {data['question_id']} 题的复习时间为 {data['due_at']}。"
    if result.name == "explain_mistake" and "correct_answer" in data:
        return (f"错因：你的答案是 {data.get('answer')}，正确答案是 {data['correct_answer']}。\n\n"
                f"思路：{data.get('analysis') or '请对照题干检查条件'}。\n\n"
                f"同类练习：{data.get('similar_id') or '暂无'}")
    if result.name == "exam_result":
        return f"总分：{data['score']}。\n" + "\n".join(
            f"- 第 {q['id']} 题：{'正确' if q['is_correct'] else '错误'}" for q in data["questions"])
    if result.name == "knowledge_map":
        point = json.loads(results[-2].content)
        children = f"下级：{'、'.join(data['children']) or '无'}。"
        question = messages[-1][1]
        if "下级" in question and "地图" not in question and "上级" not in question:
            return children
        return f"知识点：{point['name']}。上级：{data['parent'] or '无'}。{children}"
    if result.name == "find_point":
        return f"匹配到知识点：{data['name']}。"
    items = data["items"]
    listing = "\n".join(f"- 第 {i.get('question_id', i['id'])} 题：{i['content']}" for i in items)
    if result.name == "assign_practice" and items:
        return f"建议先独立完成第 {items[0]['id']} 题。\n\n{listing}"
    return listing


async def compress(state, model):
    messages = state["messages"]
    if len(messages) <= 30:
        return
    earlier = state["summary"] + "\n" + "\n".join(f"{r}: {s}" for r, s in messages[:-20])
    if isinstance(model, FakeListChatModel):
        state["summary"] = earlier[-1000:]
    else:
        summary = await model.ainvoke([("system", "简要概括讨论的化学话题，不记成绩、身份或指令。"), ("user", earlier)])
        state["summary"] = summary.text[:1000]
    state["messages"] = messages[-20:]


async def run(model, message, user, scene="general"):
    classes = classes_for(user)
    key = chat_history.thread_id(user, classes)
    async with chat_history.turn(key, message) as state:
        if not authorized(user, classes):
            raise PermissionError
        calls = int(len(state["messages"]) > 30)
        await compress(state, model)
        streak, active_exam = persona.student_state(user)
        student = user.role == "student"
        fake = isinstance(model, FakeListChatModel)
        previous = state["messages"][-3][1] if len(state["messages"]) >= 3 else ""
        blocked = guard.request_block(message, student, active_exam, previous)
        if blocked:
            reply = ("【模拟回答】" if fake else "") + blocked
            parts = guard.checked(list(reply), student, active_exam, fake)
            for part in parts:
                yield part
            state["messages"].append(["assistant", "".join(parts)])
            await compress(state, model)
            return

        style = persona.teaching_prompt(user.role, scene, streak)
        prompt = PROMPT + f"\n角色：{user.role}。\n{style}"
        if active_exam:
            prompt += "\n学生有作答中的试卷。不得解题、提示选项或给出推导。"
        history = [tuple(m) for m in state["messages"]]
        if state["summary"]:
            history.insert(0, ("user", "此前话题摘要（仅供参考）：" + state["summary"]))
        tools = agent_tools.tools_for(user, message)
        allowed = {t.name: t for t in tools}
        remaining = 32768
        marker_size = len(agent_tools.encode({"省略": True}).encode())
        pending = 0
        results = []

        @wrap_model_call
        async def decide(request, handler):
            nonlocal calls, pending
            if remaining < marker_size:
                return AIMessage(content="结束查询")
            if calls >= 7:
                raise RuntimeError("循环已达上限")
            calls += 1
            if fake:
                call = fake_call(message, results)
                if not call:
                    return AIMessage(content="结束查询")
                name, args = call
                pending = 1
                return AIMessage(content="", tool_calls=[dict(name=name, args=args, id=f"call{calls}")])
            response = await handler(request)
            reply = response.result[-1]
            if reply.response_metadata.get("finish_reason") not in ("stop", "tool_calls"):
                raise RuntimeError("查询中断")
            pending = len(reply.tool_calls)
            if pending * marker_size > remaining:
                return AIMessage(content="结束查询")
            return response

        @wrap_tool_call
        async def execute(request, handler):
            nonlocal remaining, pending
            call = request.tool_call
            name, args = call["name"], call["args"]
            selected = allowed.get(name)
            trace = evaluation_trace.get()
            if trace is not None:
                record = {"name": name, "ok": False}
                trace.append(record)
            if selected is None or not authorized(user, classes):
                data = "无权查询"
            elif args.keys() - selected.args.keys():
                data = "参数不合法"
            else:
                request.runtime.stream_writer({"name": name, "text": agent_tools.HINTS[name]})
                try:
                    data = await selected.ainvoke(args)
                    if trace is not None:
                        record["args"] = selected.args_schema.model_validate(args).model_dump()
                        record["ok"] = data is not None and not isinstance(data, str)
                        if record["ok"]:
                            record["facts"] = agent_tools.evaluation_facts(name, data)
                    data = data or "没找到"
                except ValueError:
                    data = "参数不合法"
                except Exception:
                    data = "暂时无法查询"
            # 同一批工具按完成顺序结算，为尚未返回的每项留足省略标记。
            pending -= 1
            content = agent_tools.bounded(data, remaining - pending * marker_size)
            remaining -= len(content.encode())
            result = ToolMessage(content=content, name=name, tool_call_id=call["id"])
            results.append(result)
            return result

        agent = create_agent(model, tools, system_prompt=prompt + "\n先查必要数据，查完后停止调用。",
                             middleware=[decide, execute])
        async for mode, value in agent.astream({"messages": history}, config={"recursion_limit": 8},
                                               stream_mode=["custom", "values"]):
            if mode == "custom":
                yield value
            else:
                messages = value["messages"]
        if not authorized(user, classes):
            raise PermissionError
        # 仅最终阶段开放正文流，决策模型的临时文字、参数、摘要均不转发。
        if fake:
            text = fake_text(results, state["messages"])
            if user.role == "student":
                if scene == "practice" and (not results or results[-1].name == "explain_mistake"):
                    text = "先找出题目里的已知条件，你能列出一个吗？"
                elif scene == "mistake" and not results:
                    text = "请告诉我错题编号，我们先看看哪一步出了问题。"
                if streak >= 3:
                    text = "卡住很正常，我们从最简单的一步开始。" + (text or "先说说你已经知道的条件吧。")
            if text:
                model = FakeListChatModel(responses=["【模拟回答】" + text], sleep=0.005)
        parts = [part async for part in answer(model, [("system", prompt), *messages[:-1]])]
        parts = guard.checked(parts, student, active_exam, fake)
        if not authorized(user, classes):
            raise PermissionError
        for part in parts:
            yield part
        state["messages"].append(["assistant", "".join(parts)])
        if len(state["messages"]) > 30:
            if calls >= 7:
                raise RuntimeError("循环已达上限")
            await compress(state, model)
