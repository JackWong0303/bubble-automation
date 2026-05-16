from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class _FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class TranslationRequest(_FrozenModel):
    message_id: str
    text: str
    artist: str | None = None
    room: str | None = None
    speaker: str | None = None
    target_language: str
    source_payload: dict[str, Any]


class RouteDecision(_FrozenModel):
    tier: Literal["A"] = "A"
    model_name: str
    prompt_version: str
    target_language: str
    reasons: list[str]


class DuplicateTranslation(_FrozenModel):
    message_id: str
    state: Literal["sent", "processing"]


class TranslationResult(_FrozenModel):
    status: Literal["translated", "duplicate", "processing"]
    request: TranslationRequest
    route: RouteDecision | None = None
    translated_text: str | None = None
    duplicate: DuplicateTranslation | None = None
