from __future__ import annotations

import json

import httpx
from fastapi import HTTPException

from ..core.config import Settings


OPENROUTER_TIMEOUT_SECONDS = 30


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
