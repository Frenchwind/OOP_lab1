"""Локальный учебный A2A JSON-RPC по методичке ЛР9."""
import hmac
import os
from functools import lru_cache
from uuid import uuid4

from fastapi import FastAPI, Header

from editorial_graph import CLAIM, build_graph

URL = "http://127.0.0.1:8009/a2a"

@lru_cache(maxsize=1)
def live_graph():
    return build_graph(with_review=False)

def create_app(graph_factory=live_graph):
    app = FastAPI()
    tasks = {}

    @app.get("/.well-known/agent-card.json")
    def card():
        return {
            "name": "Миф или факт", "version": "1.0.0",
            "description": "Проверка утверждений по публикациям",
            "supportedInterfaces": [{"url": URL, "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}],
            "capabilities": {"streaming": False},
            "securitySchemes": {"bearer": {"httpAuthSecurityScheme": {"scheme": "Bearer"}}},
            "securityRequirements": [{"schemes": {"bearer": {"list": []}}}],
            "defaultInputModes": ["text/plain"], "defaultOutputModes": ["text/plain"],
            "skills": [{"id": "myth-check", "name": "Проверка мифа", "description": "Вердикт с источниками",
                        "tags": ["fact-check"], "examples": [CLAIM]}],
        }

    @app.post("/a2a")
    def rpc(body: dict, authorization: str = Header(default="")):
        envelope = {"jsonrpc": "2.0", "id": body.get("id")}

        def error(code, message):
            return {**envelope, "error": {"code": code, "message": message}}

        token = os.getenv("A2A_TOKEN", "")
        if not token or not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
            return error(-32001, "Unauthorized")
        if body.get("jsonrpc") != "2.0":
            return error(-32600, "Invalid Request")
        method = body.get("method")
        params = body.get("params", {})
        if not isinstance(params, dict):
            return error(-32602, "Invalid params")
        if method == "GetTask":
            task_id = params.get("id")
            task = tasks.get(task_id) if isinstance(task_id, str) else None
            return {**envelope, "result": task} if task else error(-32004, "Task not found")
        if method != "SendMessage":
            return error(-32601, "Method not found")
        message = params.get("message", {})
        parts = message.get("parts", []) if isinstance(message, dict) else []
        if not isinstance(parts, list) or not all(isinstance(p, dict) and isinstance(p.get("text"), str) for p in parts):
            return error(-32602, "Ожидаются текстовые части сообщения")
        claim = " ".join(p["text"] for p in parts).strip()
        if not 1 <= len(claim) <= 500:
            return error(-32602, "Длина сообщения должна быть от 1 до 500 символов")
        task_id = str(uuid4())
        try:
            result = graph_factory().invoke({"claim": claim}, {"configurable": {"thread_id": task_id}})
        except Exception:
            return error(-32603, "Не удалось выполнить проверку утверждения")
        task = {"id": task_id, "contextId": task_id, "status": {"state": "TASK_STATE_COMPLETED"},
                "artifacts": [{"artifactId": "report", "parts": [{"text": result["report"]}]}],
                "metadata": {"verdict": result["verdict"], "papers": len(result["papers"])}}
        tasks[task_id] = task
        return {**envelope, "result": {"task": task}}

    return app

app = create_app()
