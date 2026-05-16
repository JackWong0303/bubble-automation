from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request

from ..core.config import Settings
from ..core.models import TranslationRequest
from ..core.orchestrator import build_translation_orchestrator
from ..services.messages import (
    dedup_message_id,
    format_telegram_message,
    parse_payload,
)
from ..services.telegram import send_telegram_message


router = APIRouter()


@router.get("/health")
async def health() -> dict[str, bool]:
    return {"ok": True}


@router.post("/bubble-notification")
async def bubble_notification(
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> dict[str, bool]:
    settings = get_verified_settings(x_webhook_secret)

    try:
        payload = parse_payload(await request.body(), request.headers.get("content-type", ""))
    except (json.JSONDecodeError, ValueError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    await send_telegram_message(format_telegram_message(payload), settings)
    return {"ok": True}


@router.post("/bubble-message")
async def bubble_message(
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> dict[str, Any]:
    settings = get_verified_settings(x_webhook_secret)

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

    translation_request = TranslationRequest(
        message_id=message_id,
        text=text,
        artist=payload.get("artist") if isinstance(payload.get("artist"), str) else None,
        room=payload.get("room") if isinstance(payload.get("room"), str) else None,
        speaker=payload.get("speaker") if isinstance(payload.get("speaker"), str) else None,
        target_language=settings.translation_target_language,
        source_payload=payload,
    )

    try:
        result = await build_translation_orchestrator(settings).translate(translation_request)
    except RuntimeError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    if result.status == "duplicate":
        return {"ok": True, "translated": False, "duplicate": True}
    if result.status == "processing":
        raise HTTPException(status_code=409, detail="Message is already being processed")
    return {"ok": True, "translated": True}


def get_verified_settings(x_webhook_secret: str | None) -> Settings:
    try:
        settings = Settings.from_env()
    except RuntimeError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    if x_webhook_secret != settings.webhook_secret:
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    return settings
