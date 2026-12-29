"""Delayed deletion of bot messages that survives restarts (issue #187).

Due times live in the database. The loop runs in the web process from its start
(FastAPI lifespan), not in the bot's JobQueue: that one starts only with the first
webhook update after a restart, which can be later than Telegram's 48-hour limit.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import TYPE_CHECKING

from django.conf import settings
from django.utils import timezone

from src.core.repositories import telegram_message_deletion_repository
from src.utils.async_compat import maybe_await

if TYPE_CHECKING:
    from telegram import Bot

logger = logging.getLogger(__name__)

# Telegram refuses to delete a bot message sent longer ago than this.
TELEGRAM_DELETE_WINDOW = timedelta(hours=48)
_FIRST_RUN_DELAY_SECONDS = 60


def create_bot() -> Bot:
    """Bot with explicit timeouts; use as ``async with create_bot() as bot``."""
    # Imported here: the web app must not load python-telegram-bot at startup (issue #179).
    from telegram import Bot
    from telegram.request import HTTPXRequest

    request = HTTPXRequest(
        connect_timeout=getattr(settings, "TELEGRAM_CONNECT_TIMEOUT", 10.0),
        read_timeout=getattr(settings, "TELEGRAM_READ_TIMEOUT", 15.0),
    )
    return Bot(token=settings.TELEGRAM_BOT_TOKEN, request=request)


async def schedule_deletion(chat_id: str, message_id: int, after: timedelta) -> None:
    """Remember to delete a message just sent; never raises (it only stays in the chat)."""
    now = timezone.now()
    try:
        await maybe_await(
            telegram_message_deletion_repository.create(
                chat_id, message_id, delete_after=now + after, expires_at=now + TELEGRAM_DELETE_WINDOW
            )
        )
    except Exception:
        logger.warning("Could not schedule deletion of message %s in chat %s", message_id, chat_id, exc_info=True)


async def delete_due_messages() -> None:
    """Delete every due message; one that fails temporarily stays for the next run."""
    repo = telegram_message_deletion_repository
    now = timezone.now()
    expired = await maybe_await(repo.delete_expired(now))
    if expired:
        logger.warning("Gave up deleting %d Telegram message(s): older than 48 hours", expired)
    due = await maybe_await(repo.get_due(now))
    if not due:
        return

    from telegram.error import BadRequest, Forbidden, TelegramError

    async with create_bot() as bot:
        for row in due:
            try:
                await bot.delete_message(chat_id=row.chat_id, message_id=row.message_id)
            except (BadRequest, Forbidden) as exc:
                # Already deleted by the user, or the bot is blocked: retrying cannot help.
                logger.info("Message %s in chat %s not deleted: %s", row.message_id, row.chat_id, exc)
            except TelegramError as exc:
                logger.warning(
                    "Deleting message %s in chat %s failed, will retry: %s",
                    row.message_id, row.chat_id, type(exc).__name__,
                )
                continue
            await maybe_await(repo.delete(row.pk))


async def run_deletion_loop() -> None:
    """Run ``delete_due_messages`` periodically until cancelled."""
    delay = _FIRST_RUN_DELAY_SECONDS
    while True:
        await asyncio.sleep(delay)
        delay = settings.MESSAGE_DELETION_INTERVAL_SECONDS
        try:
            await delete_due_messages()
        except Exception as exc:
            # Type only: python-telegram-bot's InvalidToken text contains the bot token.
            logger.warning("Deleting due Telegram messages failed, will retry: %s", type(exc).__name__)
