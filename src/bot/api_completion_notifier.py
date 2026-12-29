"""Telegram message about habits completed through the REST API (issue #184).

Runs as a FastAPI background task after the response, so nothing here may raise:
the completion is already saved, and a lost message is only logged.
"""

from __future__ import annotations

import html
import logging
from dataclasses import dataclass
from datetime import date

from django.conf import settings

from src.bot.formatters import format_habit_completion_message
from src.bot.messages import msg
from src.models.habit_completion_result import HabitCompletionResult

logger = logging.getLogger(__name__)

TELEGRAM_MESSAGE_LIMIT = 4096
_SEPARATOR = "\n\n———\n\n"


@dataclass(frozen=True)
class ApiCompletion:
    """One completion to report; ``past_date`` is set only for a day before today."""

    result: HabitCompletionResult
    past_date: date | None = None


def build_messages(completions: list[ApiCompletion], language: str) -> list[str]:
    """One combined text, split between habits only when it exceeds Telegram's limit."""
    messages: list[str] = []
    current = msg('INFO_COMPLETED_VIA_API', language)
    joiner = "\n\n"
    for completion in completions:
        block = format_habit_completion_message(completion.result, language)
        if completion.past_date is not None:
            header = msg(
                'SUCCESS_BACKDATE_COMPLETED',
                language,
                habit_name=html.escape(completion.result.habit_name),
                date=completion.past_date.strftime("%d %b %Y"),
            )
            block = f"{header}\n\n{block}"
        if len(current) + len(joiner) + len(block) > TELEGRAM_MESSAGE_LIMIT:
            messages.append(current)
            current = block
        else:
            current += joiner + block
        joiner = _SEPARATOR
    messages.append(current)
    return messages


async def _send(chat_id: str, texts: list[str]) -> None:
    # Imported here: the API must not load python-telegram-bot at startup (issue #179).
    from telegram import Bot
    from telegram.request import HTTPXRequest

    request = HTTPXRequest(
        connect_timeout=getattr(settings, "TELEGRAM_CONNECT_TIMEOUT", 10.0),
        read_timeout=getattr(settings, "TELEGRAM_READ_TIMEOUT", 15.0),
    )
    async with Bot(token=settings.TELEGRAM_BOT_TOKEN, request=request) as bot:
        for text in texts:
            await bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML")


async def notify_api_completions(
    telegram_id: str | None, language: str, completions: list[ApiCompletion]
) -> None:
    """Send the message; never raises."""
    if not telegram_id or not completions:
        return
    try:
        await _send(telegram_id, build_messages(completions, language))
    except Exception as exc:
        # Type only: python-telegram-bot's InvalidToken text contains the bot token.
        logger.warning("API completion notice to %s failed: %s", telegram_id, type(exc).__name__)
