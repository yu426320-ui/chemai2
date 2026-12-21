import os
from pathlib import Path

from dotenv import dotenv_values
from fastapi import HTTPException
from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessageChunk
from langchain_openai import ChatOpenAI

ENV = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
PROMPT = """你是本课程的化学助教，只回答课程相关问题，无法查询个人学情或班级数据。
用耐心、清楚的语气引导提问者独立思考。
不代答正在进行的考试，不透露其他学生的信息，不提供危险实验操作建议，不羞辱或贬低他人。
先解释关键概念，再给出一个可以独立尝试的下一步。"""


def chat_model():
    key = os.getenv("OPENAI_API_KEY", ENV.get("OPENAI_API_KEY"))
    if os.getenv("CHEMAI_FAKE_MODEL", ENV.get("CHEMAI_FAKE_MODEL")) == "1" or not (key or "").strip():
        return FakeListChatModel(
            responses=["【模拟回答】以配平为例，先数出反应前后每种原子的个数，再调整化学计量数。"],
            sleep=0.035,
        )
    model = os.getenv("OPENAI_MODEL", ENV.get("OPENAI_MODEL"))
    if not model or not model.strip():
        raise HTTPException(503, "尚未配置模型名称")
    return ChatOpenAI(model=model, api_key=key,
                      base_url=os.getenv("OPENAI_BASE_URL", ENV.get("OPENAI_BASE_URL")) or None,
                      streaming=True)


async def answer(model, message):
    agent = create_agent(model, system_prompt=PROMPT)
    finish_reason = None
    async for chunk, meta in agent.astream(
        {"messages": [("user", message)]}, config={"recursion_limit": 8}, stream_mode="messages",
    ):
        if meta.get("langgraph_node") != "model" or not isinstance(chunk, AIMessageChunk):
            continue
        # 结束原因通常在没有正文的最后一帧。
        if reason := chunk.response_metadata.get("finish_reason"):
            finish_reason = reason
        if chunk.text:
            yield str(chunk.text)
    if not isinstance(model, FakeListChatModel) and finish_reason != "stop":
        raise RuntimeError("模型未正常结束回答")
