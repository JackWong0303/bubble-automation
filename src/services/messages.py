from __future__ import annotations

import json
from hashlib import sha256
from typing import Any
from urllib.parse import parse_qs


TELEGRAM_MAX_MESSAGE_LENGTH = 4096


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
