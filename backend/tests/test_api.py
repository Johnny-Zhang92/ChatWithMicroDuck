from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.main import create_app


def make_client(token: str = "unit-test-token") -> TestClient:
    return TestClient(create_app(Settings(device_token=token, provider="mock")))


def test_health_and_device_offline():
    with make_client() as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["device_online"] is False
        assert body["session"]["active"] is False
        names = {p["name"]: p for p in body["providers"]}
        assert names["mock"]["available"] is True
        assert names["qwen"]["available"] is False
        assert "unit-test-token" not in r.text
        assert client.get("/api/device").json()["online"] is False
        assert client.get("/api/session").json()["active"] is False
        r = client.post("/api/session/start", json={"provider": "mock"})
        assert r.status_code == 409  # device offline


def test_ui_websocket_welcome():
    with make_client() as client:
        with client.websocket_connect("/ws/ui") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "ui.welcome"
            assert msg["payload"]["device"]["online"] is False
            assert msg["payload"]["session"]["active"] is False
            assert {p["name"] for p in msg["payload"]["providers"]} == {"mock", "qwen"}
            assert msg["payload"]["default_provider"] == "mock"


def test_device_websocket_requires_token():
    with make_client() as client:
        with client.websocket_connect("/ws/device") as ws:
            try:
                ws.receive_json()
                raise AssertionError("should be closed")
            except WebSocketDisconnect as exc:
                assert exc.code == 4401


def test_device_websocket_hello_and_status():
    with make_client() as client:
        headers = {"Authorization": "Bearer unit-test-token"}
        with client.websocket_connect("/ws/device", headers=headers) as device:
            device.send_json({
                "version": 1, "type": "device.hello", "message_id": "h1", "timestamp": 0,
                "payload": {"device_id": "duck-test", "name": "Duck Test", "version": "0.1.0",
                            "capabilities": {"capture": True, "playback": True}},
            })
            welcome = device.receive_json()
            assert welcome["type"] == "device.welcome"
            assert welcome["payload"]["protocol_version"] == 1
            device.send_json({
                "version": 1, "type": "device.heartbeat", "message_id": "h2", "timestamp": 0,
                "payload": {"state": "IDLE", "active_stream": None, "metrics": {}},
            })
            assert client.get("/api/device").json()["online"] is True
            with client.websocket_connect("/ws/ui") as ui:
                msg = ui.receive_json()
                assert msg["type"] == "ui.welcome"
                assert msg["payload"]["device"]["online"] is True
                assert msg["payload"]["device"]["device_id"] == "duck-test"
