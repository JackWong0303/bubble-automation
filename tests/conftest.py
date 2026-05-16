import pytest
from telegram.error import TelegramError

from src.core.config import Settings
from src.core.models import DuplicateTranslation, TranslationRequest, TranslationResult
from src.services import dedup


@pytest.fixture
def set_required_env(monkeypatch):
    def apply(*, redis_url=True):
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:ABC")
        monkeypatch.setenv("TELEGRAM_CHAT_ID", "456")
        monkeypatch.setenv("WEBHOOK_SECRET", "test-secret")
        if redis_url:
            monkeypatch.setenv("KEY_VALUE_URL", "redis://render-kv:6379")
        else:
            monkeypatch.delenv("KEY_VALUE_URL", raising=False)
            monkeypatch.delenv("REDIS_URL", raising=False)

    return apply


@pytest.fixture
def settings_factory():
    def make_settings(**overrides):
        values = {
            "telegram_bot_token": "123:ABC",
            "telegram_chat_id": "456",
            "webhook_secret": "test-secret",
        }
        values.update(overrides)
        return Settings(**values)

    return make_settings


@pytest.fixture
def translation_request():
    return TranslationRequest(
        message_id="abc123",
        text="오늘",
        artist="haewon",
        room="해오니",
        speaker="해원",
        target_language="Traditional Chinese",
        source_payload={
            "message_id": "abc123",
            "text": "오늘",
            "artist": "haewon",
            "room": "해오니",
            "speaker": "해원",
        },
    )


@pytest.fixture
def fake_redis():
    return FakeRedis()


@pytest.fixture
def fake_redis_client(monkeypatch, fake_redis):
    monkeypatch.setattr(dedup.redis.Redis, "from_url", lambda url, **kwargs: fake_redis)
    return fake_redis


@pytest.fixture
def fake_translation_orchestrator_factory():
    def build(status, calls):
        return FakeTranslationOrchestrator(status, calls)

    return build


@pytest.fixture
def patch_openrouter_success(monkeypatch):
    from src.services import openrouter

    def apply(*, content="今天"):
        recorded = {}

        class FakeMessage:
            pass

        FakeMessage.content = content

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
        return recorded

    return apply


@pytest.fixture
def patch_openrouter_error(monkeypatch):
    from src.services import openrouter

    def apply(error):
        class FakeChat:
            async def send_async(self, **kwargs):
                raise error

        class FakeOpenRouter:
            def __init__(self, api_key, timeout_ms):
                self.chat = FakeChat()

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, traceback):
                return None

        monkeypatch.setattr(openrouter, "OpenRouter", FakeOpenRouter)

    return apply


@pytest.fixture
def patch_telegram_success(monkeypatch):
    from src.services import telegram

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
    return recorded


@pytest.fixture
def patch_telegram_error(monkeypatch):
    from src.services import telegram

    def apply(error=None):
        class FakeBot:
            def __init__(self, token):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, traceback):
                return None

            async def send_message(self, **kwargs):
                raise error or TelegramError("telegram failed")

        monkeypatch.setattr(telegram, "Bot", FakeBot)

    return apply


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


class FakeTranslationOrchestrator:
    def __init__(self, status, calls):
        self.status = status
        self.calls = calls

    async def translate(self, request):
        self.calls.append(request)
        if self.status == "translated":
            return TranslationResult(
                status="translated",
                request=request,
                translated_text="今天",
            )
        if self.status == "duplicate":
            return TranslationResult(
                status="duplicate",
                request=request,
                duplicate=DuplicateTranslation(message_id=request.message_id, state="sent"),
            )
        if self.status == "processing":
            return TranslationResult(
                status="processing",
                request=request,
                duplicate=DuplicateTranslation(message_id=request.message_id, state="processing"),
            )
        raise AssertionError(f"unexpected fake status: {self.status}")


@pytest.fixture
def unexpected_sync():
    return _unexpected_sync


@pytest.fixture
def unexpected_async():
    return _unexpected_async


def _unexpected_sync(name):
    def fail(*args, **kwargs):
        raise AssertionError(f"{name} should not be called")

    return fail


def _unexpected_async(name):
    async def fail(*args, **kwargs):
        raise AssertionError(f"{name} should not be called")

    return fail
