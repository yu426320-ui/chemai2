# Regression: ISSUE-001 — 工具结果刚好用完预算时不得发送空消息
# Found by /qa on 2026-12-22
# Report: .gstack/qa-reports/run-20261222T111808Z/qa-report-localhost-2026-12-22.md
import json

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.runnables import RunnableLambda
from langchain_openai import ChatOpenAI

from app import agent, agent_tools
from test_agent_tools import account, toolkit
from test_exams import api


@pytest.mark.anyio
@pytest.mark.parametrize("parallel", [1, 2])
async def test_exact_fit_tools(api, db, monkeypatch, parallel):
    search = toolkit(db)["search_questions"]
    item, = search.invoke({})
    item["content"] = ""
    size = 32768 - len(agent_tools.encode({"items": [item]}).encode())
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE questions SET content=? WHERE id=?", ("x" * size, item["id"]))

    decisions = []
    results = []

    def decide(messages):
        decisions.append(messages)
        calls = [{"name": "search_questions", "args": {}, "id": str(i)} for i in range(parallel)]
        return AIMessage(content="", tool_calls=calls if len(decisions) == 1 else [],
                         response_metadata={"finish_reason": "tool_calls" if len(decisions) == 1 else "stop"})

    async def answer(model, messages):
        results.extend(m.content for m in messages if isinstance(m, ToolMessage))
        yield "完成"

    monkeypatch.setattr(ChatOpenAI, "bind_tools", lambda *a, **kw: RunnableLambda(decide))
    monkeypatch.setattr(agent, "answer", answer)
    model = ChatOpenAI(model="local", api_key="dummy", base_url="https://local.invalid", max_retries=0)
    parts = [p async for p in agent.run(model, "搜题", account(db))]
    assert parts[-1] == "完成"
    assert len(results) == parallel and all(results)
    assert sum(len(r.encode()) for r in results) <= 32768
    if parallel == 1:
        assert len(results[0].encode()) == 32768 and len(decisions) == 1
    else:
        assert all(json.loads(r)["省略"] for r in results)
