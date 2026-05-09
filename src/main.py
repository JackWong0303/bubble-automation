from __future__ import annotations

from fastapi import FastAPI

from .api.routes import router
from .core.config import (
    DEFAULT_DEDUP_DB_PATH,
    DEFAULT_DEDUP_PROCESSING_TTL_SECONDS,
    DEFAULT_OPENROUTER_MODEL,
    DEFAULT_TRANSLATION_TARGET_LANGUAGE,
    Settings,
    parse_positive_int,
)
from .services.dedup import (
    claim_message_for_processing,
    initialize_dedup_db,
    mark_message_sent,
    release_message_claim,
)
from .services.messages import (
    TELEGRAM_MAX_MESSAGE_LENGTH,
    dedup_message_id,
    format_telegram_message,
    format_translated_telegram_message,
    parse_payload,
    stringify,
    truncate_message,
)
from .services.openrouter import OPENROUTER_TIMEOUT_SECONDS, translate_text
from .services.telegram import TELEGRAM_TIMEOUT_SECONDS, send_telegram_message


def create_app() -> FastAPI:
    app = FastAPI(title="Bubble Telegram Forwarder")
    app.include_router(router)
    return app


app = create_app()
