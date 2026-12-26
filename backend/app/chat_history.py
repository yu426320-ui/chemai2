import asyncio
from contextlib import asynccontextmanager
from weakref import WeakValueDictionary

import aiosqlite
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from . import database


_locks = WeakValueDictionary()


def thread_id(user, classes):
    return f"{user.role}:{user.id}:" + ",".join(map(str, classes))


def connect():
    return aiosqlite.connect(database.engine.url.database, timeout=0.25)


async def history(key):
    async with connect() as db:
        rows = await db.execute_fetchall(
            "SELECT role, content, scene FROM chat_messages WHERE thread_id=? ORDER BY id", (key,))
        return [dict(role=role, content=content, scene=scene) if scene else dict(role=role, content=content)
                for role, content, scene in rows]


@asynccontextmanager
async def turn(key, question, scene="general"):
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock, connect() as db:
        saver = AsyncSqliteSaver(db)
        # 0012_chat 已建表，跳过存档包的运行时建表及全库 WAL 切换。
        saver.is_setup = True
        config = {"configurable": {"thread_id": key, "checkpoint_ns": ""}}
        last = await saver.aget(config)
        state = last["channel_values"] if last else {"summary": "", "messages": []}
        insert = "INSERT INTO chat_messages(thread_id,role,content,scene) VALUES(?,?,?,?)"
        await db.execute(insert, (key, "user", question, None if scene == "general" else scene))
        await db.commit()
        state["messages"].append(["user", question])
        yield state
        # 只在完整生成后提交原文与检查点。异常退出连接时回滚，不重放工具。
        checkpoint = empty_checkpoint()
        checkpoint["channel_values"] = state
        await db.execute(insert, (key, "assistant", state["messages"][-1][1], None))
        await db.execute("DELETE FROM checkpoints WHERE thread_id=? AND checkpoint_ns=''", (key,))
        await saver.aput(config, checkpoint, {}, {})
