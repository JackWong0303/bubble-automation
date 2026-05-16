from __future__ import annotations

from collections.abc import Awaitable, Callable

from .config import Settings
from .models import DuplicateTranslation, RouteDecision, TranslationRequest, TranslationResult
from ..services.dedup import (
    claim_message_for_processing as default_claim_message_for_processing,
    mark_message_sent as default_mark_message_sent,
    release_message_claim as default_release_message_claim,
)
from ..services.messages import (
    format_translated_telegram_message as default_format_translated_telegram_message,
)
from ..services.openrouter import TRANSLATION_PROMPT_VERSION, translate_text as default_translate_text
from ..services.telegram import send_telegram_message as default_send_telegram_message


ClaimMessageForProcessing = Callable[[str, Settings], str]
TranslateText = Callable[[str, Settings], Awaitable[str]]
FormatTranslatedTelegramMessage = Callable[..., str]
SendTelegramMessage = Callable[[str, Settings], Awaitable[None]]
MarkMessageSent = Callable[[str, Settings], None]
ReleaseMessageClaim = Callable[[str, Settings], None]


class TranslationOrchestrator:
    def __init__(
        self,
        settings: Settings,
        *,
        claim_message_for_processing: ClaimMessageForProcessing = default_claim_message_for_processing,
        translate_text: TranslateText = default_translate_text,
        format_translated_telegram_message: FormatTranslatedTelegramMessage = (
            default_format_translated_telegram_message
        ),
        send_telegram_message: SendTelegramMessage = default_send_telegram_message,
        mark_message_sent: MarkMessageSent = default_mark_message_sent,
        release_message_claim: ReleaseMessageClaim = default_release_message_claim,
    ) -> None:
        self.settings = settings
        self.claim_message_for_processing = claim_message_for_processing
        self.translate_text = translate_text
        self.format_translated_telegram_message = format_translated_telegram_message
        self.send_telegram_message = send_telegram_message
        self.mark_message_sent = mark_message_sent
        self.release_message_claim = release_message_claim

    async def translate(self, request: TranslationRequest) -> TranslationResult:
        dedup_status = self.claim_message_for_processing(request.message_id, self.settings)

        if dedup_status == "sent":
            return TranslationResult(
                status="duplicate",
                request=request,
                duplicate=DuplicateTranslation(message_id=request.message_id, state="sent"),
            )

        if dedup_status == "processing":
            return TranslationResult(
                status="processing",
                request=request,
                duplicate=DuplicateTranslation(message_id=request.message_id, state="processing"),
            )

        route = RouteDecision(
            model_name=self.settings.openrouter_model,
            prompt_version=TRANSLATION_PROMPT_VERSION,
            target_language=request.target_language,
            reasons=["default_tier_a"],
        )

        try:
            translated_text = await self.translate_text(request.text, self.settings)
            telegram_message = self.format_translated_telegram_message(
                artist=request.artist,
                room=request.room,
                original_text=request.text,
                translated_text=translated_text,
            )
            await self.send_telegram_message(telegram_message, self.settings)
        except Exception:
            self.release_message_claim(request.message_id, self.settings)
            raise

        self.mark_message_sent(request.message_id, self.settings)
        return TranslationResult(
            status="translated",
            request=request,
            route=route,
            translated_text=translated_text,
        )


def build_translation_orchestrator(settings: Settings) -> TranslationOrchestrator:
    return TranslationOrchestrator(settings)
