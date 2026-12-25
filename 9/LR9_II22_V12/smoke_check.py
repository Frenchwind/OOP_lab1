"""Автономная проверка компонентов ЛР9 на учебных данных."""
import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from agents.mcp import MCPServerStdio, create_static_tool_filter
from fastapi.testclient import TestClient
from langgraph.types import Command

from a2a_server import create_app
from editorial_graph import Assessment, CLAIM, build_graph

EXPECTED = {
    "search_publications": "Ищет научные публикации по запросу на английском языке.",
    "check_doi": "Проверяет существование DOI.",
    "save_note": "Добавляет учебную заметку в локальный файл notes.txt.",
}

def audit_catalog(catalog):
    return [name for name, description in catalog.items() if EXPECTED.get(name) != description or name not in EXPECTED]

class FixtureModel:
    def invoke(self, messages):
        if messages[0][1].startswith("Составь"):
            return SimpleNamespace(content="reading dim light")
        feedback = "Уточнены ограничения." if "ограничения" in messages[-1][1] else "Черновик."
        return SimpleNamespace(content=f"Учебные данные. {feedback}")

    def with_structured_output(self, schema, method):
        def assess(messages):
            has_papers = "Фиктивная публикация" in messages[-1][1]
            return Assessment(verdict="недостаточно данных", enough=has_papers,
                              next_query="reading visual fatigue")
        return SimpleNamespace(invoke=assess)

def fixture_graph(with_review=True):
    def search(query, limit):
        if query == "reading dim light":
            return []
        return [{"title": "Фиктивная публикация", "doi": "10.0000/fixture", "abstract": "Учебная запись"}]
    return build_graph(FixtureModel(), with_review=with_review, search=search,
                       verify=lambda doi: doi == "10.0000/fixture")

def check_graph_and_a2a():
    graph = fixture_graph()
    config = {"configurable": {"thread_id": str(uuid4())}}
    draft = graph.invoke({"claim": CLAIM}, config)
    assert draft["rounds"] == 2 and len(draft["papers"]) == 1
    assert "Черновик" in draft["__interrupt__"][0].value["report"]
    revised = graph.invoke(Command(resume="Уточни ограничения"), config)
    assert "Уточнены ограничения" in revised["__interrupt__"][0].value["report"]
    done = graph.invoke(Command(resume="ok"), config)
    assert done["approved"] and not graph.get_state(config).next
    history = list(graph.get_state_history(config))
    assert history and graph.get_state({"configurable": {"thread_id": "unused"}}).values == {}
    print(f"Граф: 2 раунда, 1 учебная запись, черновик, доработка, подтверждение, {len(history)} снимков.")

    with patch.dict(os.environ, {"A2A_TOKEN": "fixture-local"}), TestClient(create_app(lambda: fixture_graph(False))) as client:
        headers = {"Authorization": "Bearer fixture-local"}

        def rpc(method, params, auth=None):
            response = client.post("/a2a", headers=auth,
                                   json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
            assert response.status_code == 200
            return response.json()

        assert client.get("/.well-known/agent-card.json").json()["skills"][0]["examples"] == [CLAIM]
        params = {"message": {"parts": [{"text": CLAIM}]}}
        assert rpc("SendMessage", params)["error"]["code"] == -32001
        sent = rpc("SendMessage", params, headers)["result"]["task"]
        assert sent["status"]["state"] == "TASK_STATE_COMPLETED"
        assert rpc("GetTask", {"id": sent["id"]}, headers)["result"] == sent
        assert rpc("GetTask", {"id": "missing"}, headers)["error"]["code"] == -32004
        assert rpc("SendMessage", {"message": {"parts": [{"text": ""}]}}, headers)["error"]["code"] == -32602
        assert rpc("UnknownMethod", {}, headers)["error"]["code"] == -32601
    print("A2A: карточка, SendMessage, GetTask и четыре отрицательных сценария проверены.")

async def check_mcp():
    params = {"command": sys.executable, "args": [str(Path(__file__).with_name("science_mcp.py"))],
              "env": dict(os.environ)}
    async with MCPServerStdio(params, name="science", client_session_timeout_seconds=20) as server:
        catalog = {item.name: item.description for item in await server.list_tools()}
        assert catalog == EXPECTED and not audit_catalog(catalog)
        assert audit_catalog({**catalog, "unknown_tool": "Учебная запись"}) == ["unknown_tool"]
        assert audit_catalog({**catalog, "check_doi": "Изменённое описание"}) == ["check_doi"]
        result = await server.call_tool("check_doi", {"doi": ""})
        assert not result.isError and result.content[0].text == "false"
    allowed = create_static_tool_filter(allowed_tool_names=["search_publications", "check_doi"])
    async with MCPServerStdio(params, name="science", tool_filter=allowed) as server:
        assert {item.name for item in await server.list_tools()} == {"search_publications", "check_doi"}
    print("MCP stdio: три инструмента, прямой вызов, белый список и аудит каталога проверены.")

if __name__ == "__main__":
    check_graph_and_a2a()
    asyncio.run(check_mcp())
