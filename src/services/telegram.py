from __future__ import annotations

from fastapi import HTTPException
from telegram import Bot
from telegram.error import TelegramError

from ..core.config import Settings


TELEGRAM_TIMEOUT_SECONDS = 10


async def send_telegram_message(message: str, settings: Settings) -> None:
    try:
        async with Bot(settings.telegram_bot_token) as bot:
            await bot.send_message(
                chat_id=settings.telegram_chat_id,
                text=message,
                disable_web_page_preview=True,
                read_timeout=TELEGRAM_TIMEOUT_SECONDS,
                write_timeout=TELEGRAM_TIMEOUT_SECONDS,
                connect_timeout=TELEGRAM_TIMEOUT_SECONDS,
                pool_timeout=TELEGRAM_TIMEOUT_SECONDS,
            )
    except TelegramError as error:
        raise HTTPException(status_code=502, detail="Telegram request failed") from error
