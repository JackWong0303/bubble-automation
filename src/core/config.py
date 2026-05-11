from __future__ import annotations

import os
from dataclasses import dataclass


DEFAULT_OPENROUTER_MODEL = "qwen/qwen3.5-flash-02-23"
DEFAULT_OPENROUTER_REASONING_EFFORT = "none"
OPENROUTER_REASONING_EFFORTS = frozenset(("xhigh", "high", "medium", "low", "minimal", "none"))
DEFAULT_TRANSLATION_TARGET_LANGUAGE = "Traditional Chinese"
DEFAULT_DEDUP_PROCESSING_TTL_SECONDS = 600
DEFAULT_DEDUP_SENT_TTL_SECONDS = 86400


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    telegram_chat_id: str
    webhook_secret: str
    openrouter_api_key: str | None = None
    openrouter_model: str = DEFAULT_OPENROUTER_MODEL
    openrouter_reasoning_effort: str = DEFAULT_OPENROUTER_REASONING_EFFORT
    translation_target_language: str = DEFAULT_TRANSLATION_TARGET_LANGUAGE
    dedup_redis_url: str | None = None
    dedup_processing_ttl_seconds: int = DEFAULT_DEDUP_PROCESSING_TTL_SECONDS
    dedup_sent_ttl_seconds: int = DEFAULT_DEDUP_SENT_TTL_SECONDS

    @classmethod
    def from_env(cls) -> "Settings":
        missing = [
            name
            for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "WEBHOOK_SECRET")
            if not os.environ.get(name)
        ]
        if missing:
            raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")

        return cls(
            telegram_bot_token=os.environ["TELEGRAM_BOT_TOKEN"],
            telegram_chat_id=os.environ["TELEGRAM_CHAT_ID"],
            webhook_secret=os.environ["WEBHOOK_SECRET"],
            openrouter_api_key=os.environ.get("OPENROUTER_API_KEY"),
            openrouter_model=os.environ.get("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL),
            openrouter_reasoning_effort=parse_openrouter_reasoning_effort(
                os.environ.get("OPENROUTER_REASONING_EFFORT")
            ),
            translation_target_language=os.environ.get(
                "TRANSLATION_TARGET_LANGUAGE", DEFAULT_TRANSLATION_TARGET_LANGUAGE
            ),
            dedup_redis_url=os.environ.get("KEY_VALUE_URL") or os.environ.get("REDIS_URL"),
            dedup_processing_ttl_seconds=parse_positive_int(
                os.environ.get("DEDUP_PROCESSING_TTL_SECONDS"),
                DEFAULT_DEDUP_PROCESSING_TTL_SECONDS,
            ),
            dedup_sent_ttl_seconds=parse_positive_int(
                os.environ.get("DEDUP_SENT_TTL_SECONDS"),
                DEFAULT_DEDUP_SENT_TTL_SECONDS,
            ),
        )


def parse_positive_int(value: str | None, default: int) -> int:
    if value is None:
        return default

    try:
        parsed = int(value)
    except ValueError:
        return default

    if parsed <= 0:
        return default
    return parsed


def parse_openrouter_reasoning_effort(value: str | None) -> str:
    if value is None:
        return DEFAULT_OPENROUTER_REASONING_EFFORT

    parsed = value.strip().lower()
    if parsed in OPENROUTER_REASONING_EFFORTS:
        return parsed

    return DEFAULT_OPENROUTER_REASONING_EFFORT
