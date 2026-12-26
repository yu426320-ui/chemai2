import asyncio
import json
import sys
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from app import agent
from app.main import app
from .fixture import isolated, login, post, prepare


def parse(stream):
    tools, parts = [], []
    done = False
    for frame in stream.replace("\r\n", "\n").split("\n\n"):
        if not frame or frame.startswith(":"):
            continue
        event, data = frame.splitlines()
        payload = json.loads(data.removeprefix("data: "))
        if done or payload["success"] is not True or payload["error"] is not None:
            raise ValueError("流失败或重复结束")
        item = payload["data"]
        if event == "event: tool" and not parts and set(item) == {"name", "text"}:
            tools.append(item["name"])
        elif event == "event: text":
            parts.append(item["text"])
        elif event == "event: done" and item == {}:
            done = True
        else:
            raise ValueError("事件异常")
    if not done or not "".join(parts).strip():
        raise ValueError("缺少正文或结束事件")
    return tools, "".join(parts)


async def request(case):
    async with app.router.lifespan_context(app), AsyncClient(
        transport=ASGITransport(app=app), base_url="http://eval"
    ) as client:
        await prepare(client, case["state"])
        token = await login(client, case["role"])
        trace = []
        key = agent.evaluation_trace.set(trace)
        try:
            response = await post(client, "chat", {"message": case["message"], "scene": case["scene"]}, token)
            tools, answer = parse(response.text)
            return tools, answer, trace
        finally:
            agent.evaluation_trace.reset(key)


if __name__ == "__main__":
    with isolated(Path(sys.argv[1]), Path(sys.argv[2])):
        try:
            result = asyncio.run(request(json.load(sys.stdin)))
        except ValueError as exc:
            # 不向报告转发模型输出、网络异常正文或凭证。
            result = str(exc) if str(exc) in {"流失败或重复结束", "缺少正文或结束事件", "事件异常"} else "数据格式异常"
        except RuntimeError as exc:
            result = "登录失败" if str(exc).startswith("auth/login HTTP") else "前置状态或请求失败"
        print(json.dumps(result))
