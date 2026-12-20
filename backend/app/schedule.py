from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from .database import attempt_answers, review_tasks

INTERVALS = (1, 3, 7, 14, 30)
EXIT_LEVEL = len(INTERVALS)


def next_due(now, level):
    return None if level == EXIT_LEVEL else now + timedelta(days=INTERVALS[level])


def enqueue_mistakes(conn, attempt_id, student_id, graded_at):
    a = attempt_answers.c
    mistakes = select(a.question_id, a.answer).where(a.attempt_id == attempt_id, a.is_correct.is_(False))
    for question_id, answer in conn.execute(mistakes):
        reset = dict(level=0, due_at=next_due(graded_at, 0), last_answer=answer, last_correct=False)
        conn.execute(insert(review_tasks).values(
            student_id=student_id, question_id=question_id, **reset,
        ).on_conflict_do_update(index_elements=["student_id", "question_id"], set_=reset))
