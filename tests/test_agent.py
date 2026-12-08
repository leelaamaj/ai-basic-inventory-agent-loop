import csv
import json
from copy import deepcopy
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
from fastapi.testclient import TestClient
from openai import APIConnectionError
from openai.types.chat.chat_completion_message_function_tool_call import ChatCompletionMessageFunctionToolCall

from agent import MAX_ROUNDS, TOOLS, ConversationLog, InventoryAgent
from api.app import create_app


def tool(name, args, identifier):
    return ChatCompletionMessageFunctionToolCall.model_validate({
        "type": "function", "id": identifier,
        "function": {"name": name, "arguments": json.dumps(args)},
    })


def completion(content=None, calls=None):
    return SimpleNamespace(choices=[
        SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=calls)),
    ])


def scripted(*replies):
    client = Mock()
    snapshots = []
    queue = iter(replies)

    def generate(**request):
        snapshots.append(deepcopy(request))
        response = next(queue)
        if isinstance(response, Exception):
            raise response
        return response

    client.chat.completions.create.side_effect = generate
    return client, snapshots


def test_tool_interfaces():
    definitions = {tool["function"]["name"]: tool["function"] for tool in TOOLS}
    assert set(definitions) == {"list_inventory", "add_product", "update_stock", "low_stock_alerts"}
    assert all(value["description"] for value in definitions.values())
    add = definitions["add_product"]["parameters"]
    assert set(add["required"]) == {"name", "quantity", "unit"}
    assert add["properties"]["quantity"]["type"] == "number"
    assert definitions["update_stock"]["parameters"]["properties"]["product_id"]["type"] == "integer"
    assert definitions["low_stock_alerts"]["parameters"]["properties"]["threshold"]["default"] == 10


def test_multi_step_history_and_append_only_log(tmp_path):
    log = tmp_path / "conversation_log.csv"
    model, snapshots = scripted(
        completion(calls=[tool("add_product", {"name": "Cocoa", "quantity": 4, "unit": "kg"}, "add")]),
        completion(calls=[tool("low_stock_alerts", {}, "alerts")]),
        completion("Added cocoa. It is low at 4 kg."),
        completion(calls=[tool("update_stock", {"product_id": 1, "delta": 8}, "delivery")]),
        completion(calls=[tool("list_inventory", {}, "list")]),
        completion("Cocoa now has 12 kg."),
    )
    with TestClient(create_app(tmp_path / "products.csv")) as api:
        agent = InventoryAgent(model, api, ConversationLog(log))
        assert "4 kg" in agent.reply("Add cocoa with 4 kg and check alerts.")
        assert "12 kg" in agent.reply("Add 8 kg to it and list the inventory.")
        assert api.get("/inventory").json()[0]["quantity"] == 12
        first_rows = log.read_bytes()
        second_model, second_snapshots = scripted(completion("New session."))
        second = InventoryAgent(second_model, api, ConversationLog(log))
        assert second.reply("Hello!") == "New session."
        assert [message["role"] for message in second_snapshots[0]["messages"]] == ["system", "user"]
    assert log.read_bytes().startswith(first_rows)
    assert snapshots[1]["messages"][-1]["tool_call_id"] == "add"
    assert json.loads(snapshots[1]["messages"][-1]["content"])["data"]["name"] == "Cocoa"
    assert snapshots[2]["messages"][-1]["tool_call_id"] == "alerts"
    assert snapshots[3]["messages"][-2]["content"] == "Added cocoa. It is low at 4 kg."
    with log.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    assert list(rows[0]) == ["actor", "message", "tool_call", "timestamp"]
    assert [row["actor"] for row in rows] == ["user", "agent", "tool", "agent", "tool", "agent"] * 2 + ["user", "agent"]
    assert [row["tool_call"] for row in rows[:6]] == ["", "add_product", "add_product", "low_stock_alerts", "low_stock_alerts", ""]
    assert all(datetime.fromisoformat(row["timestamp"]).utcoffset() is not None for row in rows)


def test_bad_arguments_api_errors_and_timeout(tmp_path):
    log = ConversationLog(tmp_path / "conversation_log.csv")
    model, snapshots = scripted(
        completion(calls=[tool("update_stock", {"product_id": "1", "delta": 5}, "bad")]),
        completion(calls=[tool("update_stock", {"product_id": 1, "delta": 5}, "timeout")]),
        completion(calls=[tool("update_stock", {"product_id": 1, "delta": 5}, "retry")]),
        completion("The write is unconfirmed."),
    )
    api = Mock()
    api.request.side_effect = httpx.ReadTimeout("unconfirmed")
    assert InventoryAgent(model, api, log).reply("Update oat milk.") == "The write is unconfirmed."
    api.request.assert_called_once_with("PATCH", "/inventory/1", json={"delta": 5})
    assert "Invalid tool arguments" in snapshots[1]["messages"][-1]["content"]
    assert "uncertain" in snapshots[2]["messages"][-1]["content"]
    assert "paused" in snapshots[3]["messages"][-1]["content"]
    with TestClient(create_app(tmp_path / "products.csv")) as api:
        agent = InventoryAgent(model, api, log)
        assert agent._execute("update_stock", '{"product_id": 1, "delta": -3}')["status"] == 404
        assert agent._execute("shell", "{}")["error"] == "Unknown inventory tool."


def test_model_failure_and_bounded_loop(tmp_path):
    log = ConversationLog(tmp_path / "conversation_log.csv")
    unavailable, _ = scripted(APIConnectionError(request=httpx.Request("POST", "https://example.test")))
    assert "unavailable" in InventoryAgent(unavailable, Mock(), log).reply("Check stock.")
    replies = [completion(calls=[tool("unknown", {}, f"call{i}")]) for i in range(MAX_ROUNDS)]
    model, snapshots = scripted(*replies)
    assert "tool limit" in InventoryAgent(model, Mock(), log).reply("Check stock.")
    assert len(snapshots) == MAX_ROUNDS


def test_history_keeps_complete_turns_and_full_log(tmp_path, monkeypatch):
    monkeypatch.setattr("agent.MAX_HISTORY_TURNS", 2)
    model, snapshots = scripted(
        completion("First reply"),
        completion(calls=[tool("unknown", {}, "kept-call")]),
        completion("Second reply"),
        completion("Third reply"),
    )
    path = tmp_path / "conversation.csv"
    agent = InventoryAgent(model, Mock(), ConversationLog(path))
    for prompt in ("first", "second", "third"):
        agent.reply(prompt)
    messages = snapshots[-1]["messages"]
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "tool", "assistant", "user"]
    assert messages[1]["content"] == "second"
    assert messages[2]["tool_calls"][0]["id"] == messages[3]["tool_call_id"] == "kept-call"
    with path.open() as file:
        assert [r["message"] for r in csv.DictReader(file) if r["actor"] == "user"] == ["first", "second", "third"]


def test_idle_session_closes_and_next_request_starts_fresh(tmp_path, monkeypatch):
    from threading import Event

    closed = Event()
    first, second = Mock(), Mock()
    first.reply.return_value = second.reply.return_value = "ok"
    first.model_client.close.side_effect = closed.set
    monkeypatch.setattr("api.app.build_agent", Mock(side_effect=[first, second]))
    monkeypatch.setattr("api.app.SESSION_IDLE_SECONDS", 0)
    monkeypatch.setattr("api.app.SWEEP_SECONDS", 0.01)
    with TestClient(create_app(tmp_path / "products.csv")) as api:
        original = api.post("/chat", json={"message": "Hello"}).json()["session_id"]
        assert closed.wait(timeout=3)
        replacement = api.post("/chat", json={"message": "Hello again", "session_id": original})
        assert replacement.status_code == 200
        assert replacement.json()["session_id"] != original
    first.model_client.close.assert_called_once()
    second.model_client.close.assert_called_once()
