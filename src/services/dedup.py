from __future__ import annotations

import redis

from ..core.config import Settings


DEDUP_KEY_PREFIX = "bubble:dedup"


def claim_message_for_processing(message_id: str, settings: Settings) -> str:
    client = dedup_client(settings)

    if client.exists(sent_key(message_id)):
        return "sent"

    claimed = client.set(
        processing_key(message_id),
        "1",
        nx=True,
        ex=settings.dedup_processing_ttl_seconds,
    )
    if claimed:
        return "claimed"

    if client.exists(sent_key(message_id)):
        return "sent"
    return "processing"


def mark_message_sent(message_id: str, settings: Settings) -> None:
    client = dedup_client(settings)
    client.set(sent_key(message_id), "1", ex=settings.dedup_sent_ttl_seconds)
    client.delete(processing_key(message_id))


def release_message_claim(message_id: str, settings: Settings) -> None:
    dedup_client(settings).delete(processing_key(message_id))


def dedup_client(settings: Settings) -> redis.Redis:
    if not settings.dedup_redis_url:
        raise RuntimeError("KEY_VALUE_URL or REDIS_URL is required for dedup")

    return redis.Redis.from_url(
        settings.dedup_redis_url,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
    )


def processing_key(message_id: str) -> str:
    return f"{DEDUP_KEY_PREFIX}:processing:{message_id}"


def sent_key(message_id: str) -> str:
    return f"{DEDUP_KEY_PREFIX}:sent:{message_id}"
