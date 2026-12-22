from sqlalchemy import select

from . import database


def student_state(user):
    if user.role != "student":
        return 0, False
    p, a = database.practice_records.c, database.attempts.c
    with database.engine.connect() as conn:
        active = conn.scalar(select(select(a.id).where(
            a.student_id == user.id, a.status == "in_progress").exists()))
        streak = 0
        for correct in conn.scalars(select(p.is_correct).where(p.student_id == user.id)
                                    .order_by(p.answered_at.desc(), p.id.desc())):
            if correct:
                break
            streak += 1
    return streak, active


def teaching_prompt(role, scene, streak):
    if role == "teacher":
        return "严谨讲解，直接说明依据和结论，不用学生鼓励话术。"
    if scene == "practice":
        style = "引导型：每轮只给一个提示，等学生回应。追问错因也不直接选答案或算出结果。"
    elif scene == "mistake":
        style = "讲解型：一次讲一道错题，先讲错因，再讲正确思路，有同类题再给一道。缺少题目时先询问题号。"
    else:
        style = "讲解型：清楚解释概念，不主动布置任务。问为什么错时先讲错因，再讲正确思路，有同类题再给一道。"
    if streak >= 3:
        style = "鼓励型优先：先接住情绪，再把讲解难度降低一档，最低档保持不变。仍遵守以下要求。\n" + style
    return style
