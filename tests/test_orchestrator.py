import asyncio

import pytest

from src.core.orchestrator import TranslationOrchestrator
from src.services import openrouter


def test_orchestrator_translates_sends_marks_sent_and_returns_route_metadata(
    settings_factory, translation_request
):
    calls = []
    settings = settings_factory(
        openrouter_model="deepseek/deepseek-chat",
        translation_target_language="Traditional Chinese",
    )

    async def fake_translate(text, actual_settings):
        calls.append(("translate", text, actual_settings.openrouter_model))
        return "今天"

    async def fake_send(message, actual_settings):
        calls.append(("send", message, actual_settings.telegram_chat_id))

    orchestrator = TranslationOrchestrator(
        settings,
        claim_message_for_processing=lambda message_id, settings: "claimed",
        translate_text=fake_translate,
        format_translated_telegram_message=lambda **kwargs: (
            f"[{kwargs['room']}]\n{kwargs['original_text']} -> {kwargs['translated_text']}"
        ),
        send_telegram_message=fake_send,
        mark_message_sent=lambda message_id, settings: calls.append(("mark_sent", message_id)),
        release_message_claim=lambda message_id, settings: calls.append(("release", message_id)),
    )

    result = asyncio.run(orchestrator.translate(translation_request))

    assert result.status == "translated"
    assert result.translated_text == "今天"
    assert result.route is not None
    assert result.route.tier == "A"
    assert result.route.model_name == "deepseek/deepseek-chat"
    assert result.route.prompt_version == openrouter.TRANSLATION_PROMPT_VERSION
    assert result.route.target_language == "Traditional Chinese"
    assert result.route.reasons == ["default_tier_a"]
    assert calls == [
        ("translate", "오늘", "deepseek/deepseek-chat"),
        ("send", "[해오니]\n오늘 -> 今天", "456"),
        ("mark_sent", "abc123"),
    ]


def test_orchestrator_skips_sent_duplicate(
    settings_factory, translation_request, unexpected_async, unexpected_sync
):
    calls = []
    orchestrator = TranslationOrchestrator(
        settings_factory(),
        claim_message_for_processing=lambda message_id, settings: "sent",
        translate_text=unexpected_async("translate"),
        format_translated_telegram_message=unexpected_sync("format"),
        send_telegram_message=unexpected_async("send"),
        mark_message_sent=lambda message_id, settings: calls.append(("mark_sent", message_id)),
        release_message_claim=lambda message_id, settings: calls.append(("release", message_id)),
    )

    result = asyncio.run(orchestrator.translate(translation_request))

    assert result.status == "duplicate"
    assert result.duplicate is not None
    assert result.duplicate.message_id == "abc123"
    assert result.duplicate.state == "sent"
    assert result.route is None
    assert result.translated_text is None
    assert calls == []


def test_orchestrator_skips_currently_processing_message(
    settings_factory, translation_request, unexpected_async, unexpected_sync
):
    calls = []
    orchestrator = TranslationOrchestrator(
        settings_factory(),
        claim_message_for_processing=lambda message_id, settings: "processing",
        translate_text=unexpected_async("translate"),
        format_translated_telegram_message=unexpected_sync("format"),
        send_telegram_message=unexpected_async("send"),
        mark_message_sent=lambda message_id, settings: calls.append(("mark_sent", message_id)),
        release_message_claim=lambda message_id, settings: calls.append(("release", message_id)),
    )

    result = asyncio.run(orchestrator.translate(translation_request))

    assert result.status == "processing"
    assert result.duplicate is not None
    assert result.duplicate.message_id == "abc123"
    assert result.duplicate.state == "processing"
    assert result.route is None
    assert result.translated_text is None
    assert calls == []


def test_orchestrator_releases_claim_when_translation_fails(
    settings_factory, translation_request, unexpected_async, unexpected_sync
):
    calls = []

    async def failing_translate(text, settings):
        calls.append(("translate", text))
        raise RuntimeError("openrouter failed")

    orchestrator = TranslationOrchestrator(
        settings_factory(),
        claim_message_for_processing=lambda message_id, settings: "claimed",
        translate_text=failing_translate,
        format_translated_telegram_message=unexpected_sync("format"),
        send_telegram_message=unexpected_async("send"),
        mark_message_sent=lambda message_id, settings: calls.append(("mark_sent", message_id)),
        release_message_claim=lambda message_id, settings: calls.append(("release", message_id)),
    )

    with pytest.raises(RuntimeError, match="openrouter failed"):
        asyncio.run(orchestrator.translate(translation_request))

    assert calls == [("translate", "오늘"), ("release", "abc123")]


def test_orchestrator_releases_claim_when_telegram_send_fails(
    settings_factory, translation_request
):
    calls = []

    async def fake_translate(text, settings):
        calls.append(("translate", text))
        return "今天"

    async def failing_send(message, settings):
        calls.append(("send", message))
        raise RuntimeError("telegram failed")

    orchestrator = TranslationOrchestrator(
        settings_factory(),
        claim_message_for_processing=lambda message_id, settings: "claimed",
        translate_text=fake_translate,
        format_translated_telegram_message=lambda **kwargs: kwargs["translated_text"],
        send_telegram_message=failing_send,
        mark_message_sent=lambda message_id, settings: calls.append(("mark_sent", message_id)),
        release_message_claim=lambda message_id, settings: calls.append(("release", message_id)),
    )

    with pytest.raises(RuntimeError, match="telegram failed"):
        asyncio.run(orchestrator.translate(translation_request))

    assert calls == [("translate", "오늘"), ("send", "今天"), ("release", "abc123")]
