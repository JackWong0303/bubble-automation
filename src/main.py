from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs

import httpx
from fastapi import FastAPI, Header, HTTPException, Request


TELEGRAM_MAX_MESSAGE_LENGTH = 4096
TELEGRAM_TIMEOUT_SECONDS = 10
OPENROUTER_TIMEOUT_SECONDS = 30
DEFAULT_OPENROUTER_MODEL = "deepseek/deepseek-chat"
DEFAULT_TRANSLATION_TARGET_LANGUAGE = "Traditional Chinese"

app = FastAPI(title="Bubble Telegram Forwarder")


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    telegram_chat_id: str
    webhook_secret: str
    openrouter_api_key: str | None = None
    openrouter_model: str = DEFAULT_OPENROUTER_MODEL
    translation_target_language: str = DEFAULT_TRANSLATION_TARGET_LANGUAGE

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

    translated_text = await translate_text(text.strip(), settings)
    await send_telegram_message(
        format_translated_telegram_message(
            artist=payload.get("artist"),
            room=payload.get("room"),
            original_text=text.strip(),
            translated_text=translated_text,
        ),
        settings,
    )
    return {"ok": True, "translated": True}
