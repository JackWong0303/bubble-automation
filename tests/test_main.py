import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from src import main


def test_parse_json_payload():
    payload = main.parse_payload(
        json.dumps({"title": "Haewon", "text": "안녕하세요"}).encode("utf-8"),
        "application/json; charset=utf-8",
    )

    assert payload == {"title": "Haewon", "text": "안녕하세요"}


def test_parse_form_payload():
    payload = main.parse_payload(
        "title=Haewon&text=%EC%95%88%EB%85%95".encode("utf-8"),
        "application/x-www-form-urlencoded",
    )

    assert payload == {"title": "Haewon", "text": "안녕"}


def test_parse_plain_text_payload():
    payload = main.parse_payload("hello".encode("utf-8"), "text/plain")

    assert payload == {"raw": "hello"}


def test_health_returns_ok():
    client = TestClient(main.app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_bubble_notification_rejects_missing_secret(monkeypatch):
    set_required_env(monkeypatch)
    client = TestClient(main.app)

    response = client.post("/bubble-notification", json={"text": "hello"})

    assert response.status_code == 401


def test_bubble_notification_rejects_wrong_secret(monkeypatch):
    set_required_env(monkeypatch)
    client = TestClient(main.app)

    response = client.post(
        "/bubble-notification",
        headers={"X-Webhook-Secret": "wrong"},
        json={"text": "hello"},
    )

    assert response.status_code == 401


def test_bubble_notification_forwards_to_telegram(monkeypatch):
    set_required_env(monkeypatch)
    calls = []

    async def fake_send_telegram_message(message, settings):
        calls.append((message, settings))

    monkeypatch.setattr(main, "send_telegram_message", fake_send_telegram_message)
    client = TestClient(main.app)

    response = client.post(
        "/bubble-notification",
        headers={"X-Webhook-Secret": "test-secret"},
        json={
            "package": "com.bubble.test",
            "title": "Haewon",
            "message": "has new messages",
            "when": "2026-05-05T01:23:45Z",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert len(calls) == 1
    message, settings = calls[0]
    assert settings.telegram_bot_token == "123:ABC"
    assert settings.telegram_chat_id == "456"
    assert "Package: com.bubble.test" in message
    assert "Title: Haewon" in message
    assert "Message: has new messages" in message


def test_send_telegram_message_uses_bot_token_and_chat_id(monkeypatch):
    recorded = {}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"ok": True}

    class FakeAsyncClient:
        def __init__(self, timeout):
            recorded["timeout"] = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        async def post(self, url, json):
            recorded["url"] = url
            recorded["json"] = json
            return FakeResponse()

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeAsyncClient)
    settings = main.Settings(
        telegram_bot_token="123:ABC",
        telegram_chat_id="456",
        webhook_secret="test-secret",
    )

    asyncio.run(main.send_telegram_message("hello", settings))

    assert recorded["url"] == "https://api.telegram.org/bot123:ABC/sendMessage"
    assert recorded["json"]["chat_id"] == "456"
    assert recorded["json"]["text"] == "hello"


def test_send_telegram_message_raises_for_telegram_error(monkeypatch):
    class FakeResponse:
        status_code = 500

        def json(self):
            return {"ok": False}

    class FakeAsyncClient:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        async def post(self, url, json):
            return FakeResponse()

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeAsyncClient)
    settings = main.Settings(
        telegram_bot_token="123:ABC",
        telegram_chat_id="456",
        webhook_secret="test-secret",
    )

    with pytest.raises(main.HTTPException) as error:
        asyncio.run(main.send_telegram_message("hello", settings))

    assert error.value.status_code == 502


def set_required_env(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:ABC")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "456")
    monkeypatch.setenv("WEBHOOK_SECRET", "test-secret")
