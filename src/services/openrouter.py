from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException
from openrouter import OpenRouter

from ..core.config import Settings


OPENROUTER_TIMEOUT_SECONDS = 30
TRANSLATION_PROMPT_PATH = Path(__file__).with_name("translation_prompt.json")


@dataclass(frozen=True)
class TranslationPrompt:
    version: str
    system_template: str
    user_template: str
    default_context_notes: str


def load_translation_prompt(path: Path = TRANSLATION_PROMPT_PATH) -> TranslationPrompt:
    with path.open(encoding="utf-8") as prompt_file:
        data = json.load(prompt_file)

    return TranslationPrompt(
        version=data["version"],
        system_template=data["system_template"],
        user_template=data["user_template"],
        default_context_notes=data.get("default_context_notes", "(none)"),
    )


TRANSLATION_PROMPT = load_translation_prompt()
TRANSLATION_PROMPT_VERSION = TRANSLATION_PROMPT.version


def build_translation_messages(text: str, settings: Settings) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": TRANSLATION_PROMPT.system_template.format(
                target_language=settings.translation_target_language
            ),
        },
        {
            "role": "user",
            "content": TRANSLATION_PROMPT.user_template.format(
                context_notes=TRANSLATION_PROMPT.default_context_notes,
                text=text,
            ),
        },
    ]


async def translate_text(text: str, settings: Settings) -> str:
    if not settings.openrouter_api_key:
        raise HTTPException(status_code=500, detail="OPENROUTER_API_KEY is not configured")

    messages = build_translation_messages(text, settings)

    try:
        async with OpenRouter(
            api_key=settings.openrouter_api_key,
            timeout_ms=OPENROUTER_TIMEOUT_SECONDS * 1000,
        ) as client:
            response = await client.chat.send_async(
                model=settings.openrouter_model,
                messages=messages,
                temperature=0.2,
                reasoning={"effort": settings.openrouter_reasoning_effort},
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
