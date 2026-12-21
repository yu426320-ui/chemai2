import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from .auth import get_current_user
from .chat_model import answer, chat_model
from .schemas import success

router = APIRouter()
HEARTBEAT = 15


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1)


def event(name, payload):
    return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def events(parts):
    visible = False
    try:
        async for part in with_heartbeat(parts):
            if part is None:
                yield ": heartbeat\n\n"
            else:
                visible |= bool(part.strip())
                yield event("text", success({"text": part}))
    except Exception:
        visible = False
    if visible:
        yield event("done", success({}))
    else:
        yield event("done", {"success": False, "data": None, "error": "回答生成失败，请重试"})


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


@router.post("/api/chat")
async def chat(question: Question, user=Depends(get_current_user)):
    if user.role not in ("teacher", "student"):
        raise HTTPException(403, "无权访问对话")
    return StreamingResponse(
        events(answer(chat_model(), question.message)), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
