from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.storage import Inventory


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "products.csv")) as client:
        yield client


def add(client, name, quantity=10):
    return client.post("/inventory", json={"name": name, "quantity": quantity, "unit": "L"})


def test_workflow_and_threshold(client):
    assert client.get("/inventory").json() == []
    oat = add(client, " Oat milk ", 10)
    syrup = add(client, "Vanilla syrup", 3)
    assert oat.status_code == syrup.status_code == 201
    assert oat.json() == {"id": 1, "name": "Oat milk", "quantity": 10, "unit": "L"}
    assert client.get("/inventory").json() == [oat.json(), syrup.json()]
    assert client.get("/inventory/alerts").json() == [syrup.json()]
    assert client.get("/inventory/alerts?threshold=11").json() == [oat.json(), syrup.json()]
    assert client.patch("/inventory/1", json={"delta": 30}).json()["quantity"] == 40
    assert client.patch("/inventory/1", json={"delta": -12.5}).json()["quantity"] == 27.5
    assert client.patch("/inventory/2", json={"delta": -3}).json()["quantity"] == 0


@pytest.mark.parametrize("payload", [
    {"name": " ", "quantity": 3, "unit": "L"},
    {"name": "Oat", "quantity": -1, "unit": "L"},
    {"name": "Oat", "quantity": True, "unit": "L"},
    {"name": "Oat", "quantity": 1},
])
def test_invalid_new_product(client, payload):
    response = client.post("/inventory", json=payload)
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"]
    assert client.get("/inventory").json() == []


def test_errors_leave_stock_intact(client):
    assert add(client, "Oat milk", 6).status_code == 201
    duplicate = add(client, "OAT MILK")
    missing = client.patch("/inventory/30", json={"delta": 1})
    oversell = client.patch("/inventory/1", json={"delta": -7})
    assert duplicate.status_code == oversell.status_code == 409
    assert missing.status_code == 404
    assert "already exists" in duplicate.json()["detail"]
    assert "does not exist" in missing.json()["detail"]
    assert "Insufficient stock" in oversell.json()["detail"]
    assert client.patch("/inventory/1", json={"delta": "one"}).status_code == 422
    assert client.get("/inventory/alerts?threshold=-1").status_code == 422
    assert client.get("/inventory/alerts?threshold=NaN").status_code == 422
    assert client.get("/inventory").json()[0]["quantity"] == 6


def test_persists_across_app_lifespans(tmp_path):
    path = tmp_path / "products.csv"
    with TestClient(create_app(path)) as first:
        assert add(first, "Oat milk, barista", 4).status_code == 201
        assert first.patch("/inventory/1", json={"delta": 3}).status_code == 200
    with TestClient(create_app(path)) as restarted:
        assert restarted.get("/inventory").json() == [
            {"id": 1, "name": "Oat milk, barista", "quantity": 7, "unit": "L"}
        ]
    assert path.read_text().splitlines()[0] == "id,name,quantity,unit"


def test_simultaneous_writes_are_serialized(tmp_path):
    path = tmp_path / "products.csv"
    inventory = Inventory(path)
    inventory.add({"name": "Oat milk", "quantity": 0, "unit": "L"})
    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(lambda _: Inventory(path).adjust(1, 0.1), range(32)))
    assert inventory.list()[0]["quantity"] == 3.2


def test_preview_and_openapi(client):
    assert "Conversation" in client.get("/").text
    assert client.get("/preview/chat.js").status_code == 200
    assert client.get("/docs").status_code == 200
    assert set(client.get("/openapi.json").json()["paths"]) == {
        "/inventory", "/inventory/alerts", "/inventory/{product_id}"
    }
