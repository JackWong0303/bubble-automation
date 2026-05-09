from __future__ import annotations

from fastapi import HTTPException
from openrouter import OpenRouter

from ..core.config import Settings


OPENROUTER_TIMEOUT_SECONDS = 30


async def translate_text(text: str, settings: Settings) -> str:
    if not settings.openrouter_api_key:
        raise HTTPException(status_code=500, detail="OPENROUTER_API_KEY is not configured")

    messages = [
        {
            "role": "system",
            "content": (
                "Translate Korean Bubble messages into natural "
                f"{settings.translation_target_language}. Preserve tone, slang, cuteness, "
                "jokes, and line breaks. Output the translation only."
            ),
        },
        {"role": "user", "content": text},
    ]

    try:
        async with OpenRouter(
            api_key=settings.openrouter_api_key,
            timeout_ms=OPENROUTER_TIMEOUT_SECONDS * 1000,
        ) as client:
            response = await client.chat.send_async(
                model=settings.openrouter_model,
                messages=messages,
                temperature=0.2,
            )
    except Exception as error:
        raise HTTPException(status_code=502, detail="OpenRouter request failed") from error

    try:
        translated_text = response.choices[0].message.content.strip()
    except (AttributeError, IndexError, TypeError) as error:
        raise HTTPException(status_code=502, detail="OpenRouter returned an invalid response") from error

    if not translated_text:
        raise HTTPException(status_code=502, detail="OpenRouter returned an empty translation")

    return translated_text
