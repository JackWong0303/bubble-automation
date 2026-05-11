import asyncio
import json
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from telegram.error import TelegramError

from src import main
from src.api import routes
from src.core.config import DEFAULT_OPENROUTER_MODEL, Settings
from src.services import dedup, messages, openrouter, telegram


def test_parse_json_payload():
    payload = messages.parse_payload(
        json.dumps({"title": "Haewon", "text": "안녕하세요"}).encode("utf-8"),
        "application/json; charset=utf-8",
    )

    assert payload == {"title": "Haewon", "text": "안녕하세요"}


def test_parse_form_payload():
    payload = messages.parse_payload(
        "title=Haewon&text=%EC%95%88%EB%85%95".encode("utf-8"),
        "application/x-www-form-urlencoded",
    )

    assert payload == {"title": "Haewon", "text": "안녕"}


def test_parse_plain_text_payload():
    payload = messages.parse_payload("hello".encode("utf-8"), "text/plain")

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

    monkeypatch.setattr(routes, "send_telegram_message", fake_send_telegram_message)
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


def test_format_translated_telegram_message_contains_original_and_translation():
    message = messages.format_translated_telegram_message(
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
    monkeypatch.setattr(dedup.redis.Redis, "from_url", lambda url, **kwargs: FakeRedis())
    calls = []

    async def fake_translate_text(text, settings):
        calls.append(("translate", text, settings.openrouter_model))
        return "今天"

    async def fake_send_telegram_message(message, settings):
        calls.append(("telegram", message, settings.telegram_chat_id))

    monkeypatch.setattr(routes, "translate_text", fake_translate_text)
    monkeypatch.setattr(routes, "send_telegram_message", fake_send_telegram_message)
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
    assert calls[0] == ("translate", "오늘", DEFAULT_OPENROUTER_MODEL)
    assert calls[1][0] == "telegram"
    assert "[해오니]" in calls[1][1]
    assert "Original:\n오늘" in calls[1][1]
    assert "Translation:\n今天" in calls[1][1]


def test_bubble_message_skips_duplicate_message_id(monkeypatch, tmp_path):
    set_required_env(monkeypatch, tmp_path)
    fake_redis = FakeRedis()
    monkeypatch.setattr(dedup.redis.Redis, "from_url", lambda url, **kwargs: fake_redis)
    calls = []

    async def fake_translate_text(text, settings):
        calls.append(("translate", text))
        return "今天"

    async def fake_send_telegram_message(message, settings):
        calls.append(("telegram", message))

    monkeypatch.setattr(routes, "translate_text", fake_translate_text)
    monkeypatch.setattr(routes, "send_telegram_message", fake_send_telegram_message)
    client = TestClient(main.app)
    payload = {
        "source": "autox",
        "artist": "haewon",
        "room": "해오니",
        "message_id": "abc123",
        "text": "오늘",
        "captured_at": 1778000000,
    }

    first_response = client.post(
        "/bubble-message",
        headers={"X-Webhook-Secret": "test-secret"},
        json=payload,
    )
    second_response = client.post(
        "/bubble-message",
        headers={"X-Webhook-Secret": "test-secret"},
        json=payload,
    )

    assert first_response.status_code == 200
    assert first_response.json() == {"ok": True, "translated": True}
    assert second_response.status_code == 200
    assert second_response.json() == {"ok": True, "translated": False, "duplicate": True}
    assert len(calls) == 2
    assert calls[0] == ("translate", "오늘")
    assert calls[1][0] == "telegram"


def test_settings_reads_render_key_value_url(monkeypatch):
    set_required_env(monkeypatch)
    monkeypatch.setenv("KEY_VALUE_URL", "redis://render-kv:6379")
    monkeypatch.setenv("DEDUP_SENT_TTL_SECONDS", "3600")
    monkeypatch.setenv("OPENROUTER_REASONING_EFFORT", "minimal")

    settings = Settings.from_env()

    assert settings.dedup_redis_url == "redis://render-kv:6379"
    assert settings.dedup_sent_ttl_seconds == 3600
    assert settings.openrouter_reasoning_effort == "minimal"


def test_settings_defaults_invalid_reasoning_effort_to_none(monkeypatch):
    set_required_env(monkeypatch)
    monkeypatch.setenv("OPENROUTER_REASONING_EFFORT", "verbose")

    settings = Settings.from_env()

    assert settings.openrouter_reasoning_effort == "none"


def test_redis_dedup_claims_marks_sent_and_skips_duplicate(monkeypatch):
    fake_redis = FakeRedis()
    monkeypatch.setattr(dedup.redis.Redis, "from_url", lambda url, **kwargs: fake_redis)
    settings = Settings(
        telegram_bot_token="123:ABC",
        telegram_chat_id="456",
        webhook_secret="test-secret",
        dedup_redis_url="redis://render-kv:6379",
        dedup_processing_ttl_seconds=10,
        dedup_sent_ttl_seconds=60,
    )

    assert dedup.claim_message_for_processing("abc123", settings) == "claimed"
    dedup.release_message_claim("abc123", settings)

    assert dedup.claim_message_for_processing("abc123", settings) == "claimed"
    assert fake_redis.ttl_by_key["bubble:dedup:processing:abc123"] == 10
    assert dedup.claim_message_for_processing("abc123", settings) == "processing"

    dedup.mark_message_sent("abc123", settings)

    assert fake_redis.ttl_by_key["bubble:dedup:sent:abc123"] == 60
    assert "bubble:dedup:processing:abc123" not in fake_redis.values
    assert dedup.claim_message_for_processing("abc123", settings) == "sent"


def test_redis_dedup_releases_processing_claim(monkeypatch):
    fake_redis = FakeRedis()
    monkeypatch.setattr(dedup.redis.Redis, "from_url", lambda url, **kwargs: fake_redis)
    settings = Settings(
        telegram_bot_token="123:ABC",
        telegram_chat_id="456",
        webhook_secret="test-secret",
        dedup_redis_url="redis://render-kv:6379",
    )

    assert dedup.claim_message_for_processing("abc123", settings) == "claimed"


def test_bubble_message_requires_redis_url(monkeypatch):
    set_required_env(monkeypatch, redis_url=False)
    client = TestClient(main.app)

    response = client.post(
        "/bubble-message",
        headers={"X-Webhook-Secret": "test-secret"},
        json={"message_id": "abc123", "text": "오늘"},
    )

    assert response.status_code == 500
    assert response.json() == {"detail": "KEY_VALUE_URL or REDIS_URL is required for dedup"}


def test_translate_text_calls_openrouter(monkeypatch):
    recorded = {}

    class FakeMessage:
        content = "今天"

    class FakeChoice:
        message = FakeMessage()

    class FakeResponse:
        choices = [FakeChoice()]

    class FakeChat:
        async def send_async(self, **kwargs):
            recorded["send_kwargs"] = kwargs
            return FakeResponse()

    class FakeOpenRouter:
        def __init__(self, api_key, timeout_ms):
            recorded["api_key"] = api_key
            recorded["timeout_ms"] = timeout_ms
            self.chat = FakeChat()

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

    monkeypatch.setattr(openrouter, "OpenRouter", FakeOpenRouter)
    settings = Settings(
        telegram_bot_token="123:ABC",
        telegram_chat_id="456",
        webhook_secret="test-secret",
        openrouter_api_key="or-key",
        openrouter_model="deepseek/deepseek-chat",
        translation_target_language="Traditional Chinese",
    )

    translation = asyncio.run(openrouter.translate_text("오늘", settings))

    assert translation == "今天"
    assert recorded["api_key"] == "or-key"
    assert recorded["timeout_ms"] == openrouter.OPENROUTER_TIMEOUT_SECONDS * 1000
    assert recorded["send_kwargs"]["model"] == "deepseek/deepseek-chat"
    assert recorded["send_kwargs"]["messages"][1]["role"] == "user"
    assert "Context notes" in recorded["send_kwargs"]["messages"][1]["content"]
    assert "오늘" in recorded["send_kwargs"]["messages"][1]["content"]
    assert "Traditional Chinese" in recorded["send_kwargs"]["messages"][0]["content"]
    assert "Taiwanese and Hong Kong K-pop fans" in recorded["send_kwargs"]["messages"][0]["content"]
    assert "Output translation only" in recorded["send_kwargs"]["messages"][0]["content"]
    assert recorded["send_kwargs"]["temperature"] == 0.2
    assert recorded["send_kwargs"]["reasoning"] == {"effort": "none"}
    assert openrouter.TRANSLATION_PROMPT.version == "context-aware-v1"


def test_translate_text_uses_configured_reasoning_effort(monkeypatch):
    recorded = {}

    class FakeMessage:
        content = "今天"

    class FakeChoice:
        message = FakeMessage()

    class FakeResponse:
        choices = [FakeChoice()]

    class FakeChat:
        async def send_async(self, **kwargs):
            recorded["send_kwargs"] = kwargs
            return FakeResponse()

    class FakeOpenRouter:
        def __init__(self, api_key, timeout_ms):
            self.chat = FakeChat()

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

    monkeypatch.setattr(openrouter, "OpenRouter", FakeOpenRouter)
    settings = Settings(
        telegram_bot_token="123:ABC",
        telegram_chat_id="456",
        webhook_secret="test-secret",
        openrouter_api_key="or-key",
        openrouter_reasoning_effort="minimal",
    )

    asyncio.run(openrouter.translate_text("오늘", settings))

    assert recorded["send_kwargs"]["reasoning"] == {"effort": "minimal"}


def test_translate_text_raises_for_openrouter_sdk_error(monkeypatch):
    class FakeChat:
        async def send_async(self, **kwargs):
            raise RuntimeError("boom")

    class FakeOpenRouter:
        def __init__(self, api_key, timeout_ms):
            self.chat = FakeChat()

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            pass

    monkeypatch.setattr(openrouter, "OpenRouter", FakeOpenRouter)
    settings = Settings(
        telegram_bot_token="123:ABC",
        telegram_chat_id="456",
        webhook_secret="test-secret",
        openrouter_api_key="or-key",
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(openrouter.translate_text("오늘", settings))

    assert error.value.status_code == 502


def test_send_telegram_message_uses_python_telegram_bot(monkeypatch):
    recorded = {}

    class FakeBot:
        def __init__(self, token):
            recorded["token"] = token

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        async def send_message(self, **kwargs):
            recorded.update(kwargs)

    monkeypatch.setattr(telegram, "Bot", FakeBot)
    settings = Settings(
        telegram_bot_token="123:ABC",
        telegram_chat_id="456",
        webhook_secret="test-secret",
    )

    asyncio.run(telegram.send_telegram_message("hello", settings))

    assert recorded["token"] == "123:ABC"
    assert recorded["chat_id"] == "456"
    assert recorded["text"] == "hello"
    assert recorded["disable_web_page_preview"] is True
    assert recorded["read_timeout"] == telegram.TELEGRAM_TIMEOUT_SECONDS
    assert recorded["write_timeout"] == telegram.TELEGRAM_TIMEOUT_SECONDS


def test_send_telegram_message_raises_for_telegram_error(monkeypatch):
    class FakeBot:
        def __init__(self, token):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        async def send_message(self, **kwargs):
            raise TelegramError("telegram failed")

    monkeypatch.setattr(telegram, "Bot", FakeBot)
    settings = Settings(
        telegram_bot_token="123:ABC",
        telegram_chat_id="456",
        webhook_secret="test-secret",
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(telegram.send_telegram_message("hello", settings))

    assert error.value.status_code == 502


def set_required_env(monkeypatch, tmp_path=None, redis_url=True):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:ABC")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "456")
    monkeypatch.setenv("WEBHOOK_SECRET", "test-secret")
    if redis_url:
        monkeypatch.setenv("KEY_VALUE_URL", "redis://render-kv:6379")
    else:
        monkeypatch.delenv("KEY_VALUE_URL", raising=False)
        monkeypatch.delenv("REDIS_URL", raising=False)


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.ttl_by_key = {}

    def exists(self, key):
        return int(key in self.values)

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.values:
            return False

        self.values[key] = value
        self.ttl_by_key[key] = ex
        return True

    def delete(self, *keys):
        deleted = 0
        for key in keys:
            if key in self.values:
                deleted += 1
                del self.values[key]
            self.ttl_by_key.pop(key, None)
        return deleted
