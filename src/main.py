from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass
from hashlib import sha256
from typing import Any
from urllib.parse import parse_qs

import httpx
from fastapi import FastAPI, Header, HTTPException, Request


TELEGRAM_MAX_MESSAGE_LENGTH = 4096
TELEGRAM_TIMEOUT_SECONDS = 10
OPENROUTER_TIMEOUT_SECONDS = 30
DEFAULT_OPENROUTER_MODEL = "deepseek/deepseek-chat"
DEFAULT_TRANSLATION_TARGET_LANGUAGE = "Traditional Chinese"
DEFAULT_DEDUP_DB_PATH = "bubble_dedup.sqlite3"
DEFAULT_DEDUP_PROCESSING_TTL_SECONDS = 600

app = FastAPI(title="Bubble Telegram Forwarder")


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    telegram_chat_id: str
    webhook_secret: str
    openrouter_api_key: str | None = None
    openrouter_model: str = DEFAULT_OPENROUTER_MODEL
    translation_target_language: str = DEFAULT_TRANSLATION_TARGET_LANGUAGE
    dedup_db_path: str = DEFAULT_DEDUP_DB_PATH
    dedup_processing_ttl_seconds: int = DEFAULT_DEDUP_PROCESSING_TTL_SECONDS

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
            translation_target_language=os.environ.get(
                "TRANSLATION_TARGET_LANGUAGE", DEFAULT_TRANSLATION_TARGET_LANGUAGE
            ),
            dedup_db_path=os.environ.get("DEDUP_DB_PATH", DEFAULT_DEDUP_DB_PATH),
            dedup_processing_ttl_seconds=parse_positive_int(
                os.environ.get("DEDUP_PROCESSING_TTL_SECONDS"),
                DEFAULT_DEDUP_PROCESSING_TTL_SECONDS,
            ),
        )


def parse_payload(raw_body: bytes, content_type: str) -> dict[str, Any]:
    body = raw_body.decode("utf-8", errors="replace")
    media_type = content_type.split(";", 1)[0].strip().lower()

    if media_type == "application/json":
        parsed = json.loads(body or "{}")
        if not isinstance(parsed, dict):
            raise ValueError("JSON body must be an object")
        return parsed

    if media_type == "application/x-www-form-urlencoded":
        return {key: values[-1] if values else "" for key, values in parse_qs(body).items()}

    if body.strip().startswith("{"):
        parsed = json.loads(body)
        if not isinstance(parsed, dict):
            raise ValueError("JSON body must be an object")
        return parsed

    return {"raw": body}


def format_telegram_message(payload: dict[str, Any]) -> str:
    field_map = (
        ("package", "Package"),
        ("title", "Title"),
        ("message", "Message"),
        ("text", "Text"),
        ("ticker", "Ticker"),
        ("when", "When"),
        ("timestamp", "Timestamp"),
    )
    lines = ["Bubble notification"]

    for key, label in field_map:
        value = payload.get(key)
        if value not in (None, ""):
            lines.append(f"{label}: {stringify(value)}")

    if len(lines) == 1:
        lines.append(f"Raw: {stringify(payload)}")

    message = "\n".join(lines)
    return truncate_message(message)


def format_translated_telegram_message(
    *,
    artist: str | None,
    room: str | None,
    original_text: str,
    translated_text: str,
) -> str:
    label = room or artist or "Bubble"
    message = f"[{label}]\n\nOriginal:\n{original_text}\n\nTranslation:\n{translated_text}"
    return truncate_message(message)


def stringify(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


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


def truncate_message(message: str) -> str:
    if len(message) <= TELEGRAM_MAX_MESSAGE_LENGTH:
        return message

    suffix = "\n...[truncated]"
    return message[: TELEGRAM_MAX_MESSAGE_LENGTH - len(suffix)] + suffix


async def send_telegram_message(message: str, settings: Settings) -> None:
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    payload = {
        "chat_id": settings.telegram_chat_id,
        "text": message,
        "disable_web_page_preview": True,
    }

    try:
        async with httpx.AsyncClient(timeout=TELEGRAM_TIMEOUT_SECONDS) as client:
            response = await client.post(url, json=payload)
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail="Telegram request failed") from error

    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Telegram rejected the message")

    try:
        telegram_response = response.json()
    except json.JSONDecodeError as error:
        raise HTTPException(status_code=502, detail="Telegram returned invalid JSON") from error

    if telegram_response.get("ok") is not True:
        raise HTTPException(status_code=502, detail="Telegram returned ok=false")


async def translate_text(text: str, settings: Settings) -> str:
    if not settings.openrouter_api_key:
        raise HTTPException(status_code=500, detail="OPENROUTER_API_KEY is not configured")

    payload = {
        "model": settings.openrouter_model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Translate Korean Bubble messages into natural "
                    f"{settings.translation_target_language}. Preserve tone, slang, cuteness, "
                    "jokes, and line breaks. Output the translation only."
                ),
            },
            {"role": "user", "content": text},
        ],
        "temperature": 0.2,
    }
    headers = {
        "Authorization": f"Bearer {settings.openrouter_api_key}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=OPENROUTER_TIMEOUT_SECONDS) as client:
            response = await client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                json=payload,
                headers=headers,
            )
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail="OpenRouter request failed") from error

    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="OpenRouter rejected the translation request")

    try:
        data = response.json()
        translated_text = data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=502, detail="OpenRouter returned an invalid response") from error

    if not translated_text:
        raise HTTPException(status_code=502, detail="OpenRouter returned an empty translation")

    return translated_text


def dedup_message_id(payload: dict[str, Any], text: str) -> str:
    message_id = payload.get("message_id")
    if isinstance(message_id, str) and message_id.strip():
        return message_id.strip()

    fallback_parts = [
        stringify(payload.get("artist", "")),
        stringify(payload.get("room", "")),
        stringify(payload.get("speaker", "")),
        text,
    ]
    return sha256("|".join(fallback_parts).encode("utf-8")).hexdigest()


def claim_message_for_processing(message_id: str, settings: Settings) -> str:
    now = time.time()
    stale_before = now - settings.dedup_processing_ttl_seconds
    initialize_dedup_db(settings.dedup_db_path)

    with sqlite3.connect(settings.dedup_db_path) as connection:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO bubble_message_dedup
                (message_id, status, created_at, updated_at)
            VALUES (?, 'processing', ?, ?)
            """,
            (message_id, now, now),
        )
        if cursor.rowcount == 1:
            return "claimed"

        row = connection.execute(
            "SELECT status, updated_at FROM bubble_message_dedup WHERE message_id = ?",
            (message_id,),
        ).fetchone()
        if row is None:
            return "claimed"

        status, updated_at = row
        if status == "processing" and updated_at < stale_before:
            cursor = connection.execute(
                """
                UPDATE bubble_message_dedup
                SET updated_at = ?
                WHERE message_id = ? AND status = 'processing' AND updated_at < ?
                """,
                (now, message_id, stale_before),
            )
            if cursor.rowcount == 1:
                return "claimed"
            return "processing"

        return status


def mark_message_sent(message_id: str, settings: Settings) -> None:
    now = time.time()
    initialize_dedup_db(settings.dedup_db_path)

    with sqlite3.connect(settings.dedup_db_path) as connection:
        connection.execute(
            """
            UPDATE bubble_message_dedup
            SET status = 'sent', updated_at = ?
            WHERE message_id = ?
            """,
            (now, message_id),
        )


def release_message_claim(message_id: str, settings: Settings) -> None:
    initialize_dedup_db(settings.dedup_db_path)

    with sqlite3.connect(settings.dedup_db_path) as connection:
        connection.execute(
            "DELETE FROM bubble_message_dedup WHERE message_id = ? AND status = 'processing'",
            (message_id,),
        )


def initialize_dedup_db(db_path: str) -> None:
    directory = os.path.dirname(db_path)
    if directory:
        os.makedirs(directory, exist_ok=True)

    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS bubble_message_dedup (
                message_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )


@app.get("/health")
async def health() -> dict[str, bool]:
    return {"ok": True}


@app.post("/bubble-notification")
async def bubble_notification(
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> dict[str, bool]:
    try:
        settings = Settings.from_env()
    except RuntimeError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    if x_webhook_secret != settings.webhook_secret:
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    try:
        payload = parse_payload(await request.body(), request.headers.get("content-type", ""))
    except (json.JSONDecodeError, ValueError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    await send_telegram_message(format_telegram_message(payload), settings)
    return {"ok": True}


@app.post("/bubble-message")
async def bubble_message(
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> dict[str, bool]:
    try:
        settings = Settings.from_env()
    except RuntimeError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    if x_webhook_secret != settings.webhook_secret:
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    try:
        payload = await request.json()
    except json.JSONDecodeError as error:
        raise HTTPException(status_code=400, detail="JSON body is required") from error

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="JSON body must be an object")

    text = payload.get("text")
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(status_code=400, detail="text is required")

    text = text.strip()
    message_id = dedup_message_id(payload, text)
    dedup_status = claim_message_for_processing(message_id, settings)
    if dedup_status == "sent":
        return {"ok": True, "translated": False, "duplicate": True}
    if dedup_status == "processing":
        raise HTTPException(status_code=409, detail="Message is already being processed")

    try:
        translated_text = await translate_text(text, settings)
        await send_telegram_message(
            format_translated_telegram_message(
                artist=payload.get("artist"),
                room=payload.get("room"),
                original_text=text,
                translated_text=translated_text,
            ),
            settings,
        )
    except Exception:
        release_message_claim(message_id, settings)
        raise

    mark_message_sent(message_id, settings)
    return {"ok": True, "translated": True}
