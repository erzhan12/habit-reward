"""Text, splitting and sending of the API completion notice (issue #184)."""

import logging
import subprocess
import sys
from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from django.utils import timezone
from telegram.error import InvalidToken, TimedOut

from src.bot.api_completion_notifier import (
    TELEGRAM_MESSAGE_LIMIT,
    ApiCompletion,
    build_messages,
    notify_api_completions,
)
from src.bot.messages import msg
from src.core.models import TelegramMessageDeletion
from src.models.habit_completion_result import HabitCompletionResult


def _completion(name="Walk", past_date=None):
    return ApiCompletion(
        HabitCompletionResult(
            habit_confirmed=True, habit_name=name, streak_count=2, total_weight_applied=75.0
        ),
        past_date,
    )


@pytest.mark.parametrize("lang", ["en", "ru", "kk"])
def test_text_is_localized(lang):
    (text,) = build_messages([_completion()], lang)
    assert text.startswith(msg("INFO_COMPLETED_VIA_API", lang))
    assert msg("SUCCESS_HABIT_COMPLETED", lang, habit_name="Walk") in text


def test_names_are_escaped_once_everywhere():
    (text,) = build_messages([_completion("Run <5 km & go", date(2026, 12, 25))], "en")
    assert text.count("Run &lt;5 km &amp; go") == 2
    assert "<5" not in text and "&amp;lt;" not in text


def test_long_text_splits_between_habits():
    names = [f"Habit {i:03d} " + "x" * 80 for i in range(60)]
    messages = build_messages([_completion(name) for name in names], "en")
    assert len(messages) > 1
    assert all(len(text) <= TELEGRAM_MESSAGE_LIMIT for text in messages)
    for name in names:
        assert sum(name in text for text in messages) == 1
    assert all(text.count("<b>") == text.count("</b>") for text in messages)


@pytest.mark.asyncio
async def test_sends_html_to_user():
    bot = MagicMock()
    bot.__aenter__ = AsyncMock(return_value=bot)
    bot.__aexit__ = AsyncMock(return_value=None)
    bot.send_message = AsyncMock(return_value=MagicMock(message_id=501))
    with patch("telegram.Bot", return_value=bot):
        await notify_api_completions("42", "en", [_completion()])
    bot.send_message.assert_awaited_once()
    assert bot.send_message.await_args.kwargs["chat_id"] == "42"
    assert bot.send_message.await_args.kwargs["parse_mode"] == "HTML"
    row = await TelegramMessageDeletion.objects.aget()
    assert (row.chat_id, row.message_id) == ("42", 501)
    assert abs(row.delete_after - timezone.now() - timedelta(hours=24)) < timedelta(minutes=1)
    # Must outlast delete_after, or the cleanup drops the row before deleting the message.
    assert abs(row.expires_at - timezone.now() - timedelta(hours=48)) < timedelta(minutes=1)


@pytest.mark.asyncio
async def test_failure_is_logged_without_the_bot_token(caplog):
    error = InvalidToken("The token `123:SECRET` was rejected by the server.")
    with patch("src.bot.api_completion_notifier._send", AsyncMock(side_effect=error)):
        with caplog.at_level(logging.WARNING):
            await notify_api_completions("42", "en", [_completion()])
    assert "InvalidToken" in caplog.text
    assert "SECRET" not in caplog.text


@pytest.mark.asyncio
async def test_failure_after_the_first_part_is_only_logged(caplog):
    bot = MagicMock()
    bot.__aenter__ = AsyncMock(return_value=bot)
    bot.__aexit__ = AsyncMock(return_value=None)
    bot.send_message = AsyncMock(side_effect=[MagicMock(message_id=501), TimedOut()])
    names = [f"Habit {i:03d} " + "x" * 80 for i in range(60)]
    with patch("telegram.Bot", return_value=bot), caplog.at_level(logging.WARNING):
        await notify_api_completions("42", "en", [_completion(name) for name in names])
    assert bot.send_message.await_count == 2
    assert "TimedOut" in caplog.text
    # The part that did arrive is still deleted later.
    assert await TelegramMessageDeletion.objects.acount() == 1


def test_importing_asgi_does_not_load_telegram():
    """The notifier must keep python-telegram-bot out of web startup (issue #179)."""
    code = "import asgi, sys; sys.exit('telegram' in sys.modules)"
    env_code = (
        "import os; os.environ['DJANGO_SETTINGS_MODULE'] = 'src.habit_reward_project.settings_test'; " + code
    )
    subprocess.run([sys.executable, "-c", env_code], check=True)
