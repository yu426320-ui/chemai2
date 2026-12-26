import asyncio
import json
import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from . import agent, chat_history
from .auth import get_current_user
from .chat_model import chat_model
from .schemas import success

router = APIRouter()
HEARTBEAT = 15


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1)
    scene: Literal["general", "practice", "mistake"] = "general"


def event(name, payload):
    return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def events(parts, practice_ids=None):
    visible = False
    error = "回答生成失败，请重试"
    try:
        async for part in with_heartbeat(parts):
            if part is None:
                yield ": heartbeat\n\n"
            elif isinstance(part, dict):
                yield event("tool", success(part))
            else:
                visible |= bool(part.strip())
                yield event("text", success({"text": part}))
    except sqlite3.Error:
        visible = False
        error = "对话保存失败，请先核对已执行的操作"
    except Exception:
        visible = False
    if visible:
        yield event("done", success({"practice_ids": practice_ids} if practice_ids else {}))
    else:
        yield event("done", {"success": False, "data": None, "error": error})


async def with_heartbeat(parts):
    while True:
        pending = asyncio.create_task(anext(parts))
        try:
            while not (await asyncio.wait({pending}, timeout=HEARTBEAT))[0]:
                yield None
            part = pending.result()
        except StopAsyncIteration:
            return
        finally:
            if not pending.done():
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
        yield part


def participant(user=Depends(get_current_user)):
    if user.role not in ("teacher", "student"):
        raise HTTPException(403, "无权访问对话")
    return user


@router.get("/api/chat/history")
async def history(request: Request, user=Depends(participant)):
    if request.query_params:
        raise HTTPException(422, "无需指定对话编号")
    key = chat_history.thread_id(user, agent.classes_for(user))
    return success(await chat_history.history(key))


@router.post("/api/chat")
async def chat(question: Question, request: Request, user=Depends(participant)):
    ids = []
    args = (chat_model(), question.message, user, question.scene)
    parts = agent.run(*args, practice_ids=ids) if request.headers.get("X-Practice-List") == "1" else agent.run(*args)
    return StreamingResponse(
        events(parts, ids), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
