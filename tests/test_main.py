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


def test_format_telegram_message_handles_ocr_text():
    message = main.format_telegram_message(
        {
            "source": "render_ocr",
            "package": "com.bubble.test",
            "title": "Bubble",
            "ocr_text": "안녕하세요\n반가워요",
        }
    )

    assert message.startswith("Bubble OCR capture")
    assert "Package: com.bubble.test" in message
    assert "안녕하세요\n반가워요" in message


def test_bubble_screenshot_rejects_missing_secret(monkeypatch):
    set_required_env(monkeypatch)
    client = TestClient(main.app)

    response = client.post(
        "/bubble-screenshot",
        files={"screenshot": ("screen.png", b"fake-image", "image/png")},
    )

    assert response.status_code == 401


def test_bubble_screenshot_rejects_wrong_secret(monkeypatch):
    set_required_env(monkeypatch)
    client = TestClient(main.app)

    response = client.post(
        "/bubble-screenshot",
        headers={"X-Webhook-Secret": "wrong"},
        files={"screenshot": ("screen.png", b"fake-image", "image/png")},
    )

    assert response.status_code == 401


def test_bubble_screenshot_rejects_non_image(monkeypatch):
    set_required_env(monkeypatch)
    client = TestClient(main.app)

    response = client.post(
        "/bubble-screenshot",
        headers={"X-Webhook-Secret": "test-secret"},
        files={"screenshot": ("screen.txt", b"not an image", "text/plain")},
    )

    assert response.status_code == 400


def test_bubble_screenshot_handles_empty_ocr_result(monkeypatch):
    set_required_env(monkeypatch)
    calls = []

    def fake_extract_ocr_lines(image_bytes):
        return []

    async def fake_send_telegram_message(message, settings):
        calls.append(message)

    monkeypatch.setattr(main, "extract_ocr_lines", fake_extract_ocr_lines)
    monkeypatch.setattr(main, "send_telegram_message", fake_send_telegram_message)
    client = TestClient(main.app)

    response = client.post(
        "/bubble-screenshot",
        headers={"X-Webhook-Secret": "test-secret"},
        data={"package": "com.bubble.test", "title": "Bubble", "when": "now"},
        files={"screenshot": ("screen.png", b"fake-image", "image/png")},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True, "text_found": False}
    assert len(calls) == 1
    assert "No OCR text found." in calls[0]


def test_bubble_screenshot_sends_ocr_text_to_telegram(monkeypatch):
    set_required_env(monkeypatch)
    calls = []

    def fake_extract_ocr_lines(image_bytes):
        assert image_bytes == b"fake-image"
        return ["안녕하세요", "반가워요"]

    async def fake_send_telegram_message(message, settings):
        calls.append((message, settings))

    monkeypatch.setattr(main, "extract_ocr_lines", fake_extract_ocr_lines)
    monkeypatch.setattr(main, "send_telegram_message", fake_send_telegram_message)
    client = TestClient(main.app)

    response = client.post(
        "/bubble-screenshot",
        headers={"X-Webhook-Secret": "test-secret"},
        data={"package": "com.bubble.test", "title": "Bubble", "when": "now"},
        files={"screenshot": ("screen.png", b"fake-image", "image/png")},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True, "text_found": True}
    assert len(calls) == 1
    message, settings = calls[0]
    assert settings.telegram_bot_token == "123:ABC"
    assert "Bubble OCR capture" in message
    assert "Package: com.bubble.test" in message
    assert "안녕하세요\n반가워요" in message


def test_bubble_screenshot_returns_502_for_telegram_error(monkeypatch):
    set_required_env(monkeypatch)

    def fake_extract_ocr_lines(image_bytes):
        return ["안녕하세요"]

    async def fake_send_telegram_message(message, settings):
        raise main.HTTPException(status_code=502, detail="Telegram rejected the message")

    monkeypatch.setattr(main, "extract_ocr_lines", fake_extract_ocr_lines)
    monkeypatch.setattr(main, "send_telegram_message", fake_send_telegram_message)
    client = TestClient(main.app)

    response = client.post(
        "/bubble-screenshot",
        headers={"X-Webhook-Secret": "test-secret"},
        files={"screenshot": ("screen.png", b"fake-image", "image/png")},
    )

    assert response.status_code == 502


def test_format_translated_telegram_message_contains_original_and_translation():
    message = main.format_translated_telegram_message(
        artist="haewon",
        room="해오니",
        original_text="오늘",
        translated_text="今天",
    )

    assert message.startswith("[해오니]")
    assert "Original:\n오늘" in message
    assert "Translation:\n今天" in message


def test_bubble_message_rejects_missing_secret(monkeypatch):
    set_required_env(monkeypatch)
    client = TestClient(main.app)

    response = client.post("/bubble-message", json={"text": "오늘"})

    assert response.status_code == 401


def test_bubble_message_rejects_wrong_secret(monkeypatch):
    set_required_env(monkeypatch)
    client = TestClient(main.app)

    response = client.post(
        "/bubble-message",
        headers={"X-Webhook-Secret": "wrong"},
        json={"text": "오늘"},
    )

    assert response.status_code == 401


def test_bubble_message_rejects_empty_text(monkeypatch):
    set_required_env(monkeypatch)
    client = TestClient(main.app)

    response = client.post(
        "/bubble-message",
        headers={"X-Webhook-Secret": "test-secret"},
        json={"text": "   "},
    )

    assert response.status_code == 400


def test_bubble_message_translates_and_sends_telegram(monkeypatch):
    set_required_env(monkeypatch)
    calls = []

    async def fake_translate_text(text, settings):
        calls.append(("translate", text, settings.openrouter_model))
        return "今天"

    async def fake_send_telegram_message(message, settings):
        calls.append(("telegram", message, settings.telegram_chat_id))

    monkeypatch.setattr(main, "translate_text", fake_translate_text)
    monkeypatch.setattr(main, "send_telegram_message", fake_send_telegram_message)
    client = TestClient(main.app)

    response = client.post(
        "/bubble-message",
        headers={"X-Webhook-Secret": "test-secret"},
        json={
            "source": "autox",
            "artist": "haewon",
            "room": "해오니",
            "message_id": "abc123",
            "text": "오늘",
            "captured_at": 1778000000,
        },
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True, "translated": True}
    assert calls[0] == ("translate", "오늘", main.DEFAULT_OPENROUTER_MODEL)
    assert calls[1][0] == "telegram"
    assert "[해오니]" in calls[1][1]
    assert "Original:\n오늘" in calls[1][1]
    assert "Translation:\n今天" in calls[1][1]


def test_translate_text_calls_openrouter(monkeypatch):
    recorded = {}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "今天"}}]}

    class FakeAsyncClient:
        def __init__(self, timeout):
            recorded["timeout"] = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        async def post(self, url, json, headers):
            recorded["url"] = url
            recorded["json"] = json
            recorded["headers"] = headers
            return FakeResponse()

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeAsyncClient)
    settings = main.Settings(
        telegram_bot_token="123:ABC",
        telegram_chat_id="456",
        webhook_secret="test-secret",
        openrouter_api_key="or-key",
        openrouter_model="deepseek/deepseek-chat",
        translation_target_language="Traditional Chinese",
    )

    translation = asyncio.run(main.translate_text("오늘", settings))

    assert translation == "今天"
    assert recorded["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert recorded["headers"]["Authorization"] == "Bearer or-key"
    assert recorded["json"]["model"] == "deepseek/deepseek-chat"
    assert recorded["json"]["messages"][1] == {"role": "user", "content": "오늘"}
    assert "Traditional Chinese" in recorded["json"]["messages"][0]["content"]


def test_translate_text_raises_for_openrouter_error(monkeypatch):
    class FakeResponse:
        status_code = 500

        def json(self):
            return {}

    class FakeAsyncClient:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        async def post(self, url, json, headers):
            return FakeResponse()

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeAsyncClient)
    settings = main.Settings(
        telegram_bot_token="123:ABC",
        telegram_chat_id="456",
        webhook_secret="test-secret",
        openrouter_api_key="or-key",
    )

    with pytest.raises(main.HTTPException) as error:
        asyncio.run(main.translate_text("오늘", settings))

    assert error.value.status_code == 502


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
