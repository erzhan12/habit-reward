"""Delayed deletion of bot messages (issue #187)."""

import asyncio
import logging
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from django.utils import timezone
from fastapi.testclient import TestClient
from telegram.error import BadRequest, Forbidden, InvalidToken, TimedOut

from src.bot import message_deletion
from src.bot.message_deletion import (
    delete_due_messages,
    run_deletion_loop,
    schedule_deletion,
)
from src.core.models import TelegramMessageDeletion


async def _row(message_id, due_hours_ago=0.1, sent_hours_ago=24.1):
    now = timezone.now()
    return await TelegramMessageDeletion.objects.acreate(
        chat_id="42", message_id=message_id,
        delete_after=now - timedelta(hours=due_hours_ago),
        expires_at=now + timedelta(hours=48 - sent_hours_ago),
    )


@pytest.fixture
def bot():
    bot = MagicMock()
    bot.__aenter__ = AsyncMock(return_value=bot)
    bot.__aexit__ = AsyncMock(return_value=None)
    bot.delete_message = AsyncMock()
    with patch("telegram.Bot", return_value=bot):
        yield bot


async def _left():
    return [row.message_id async for row in TelegramMessageDeletion.objects.order_by("message_id")]


@pytest.mark.asyncio
async def test_deletes_only_due_messages(bot):
    await _row(1)
    await _row(2, due_hours_ago=-1)
    await delete_due_messages()
    bot.delete_message.assert_awaited_once_with(chat_id="42", message_id=1)
    assert await _left() == [2]


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [BadRequest("Message to delete not found"), Forbidden("bot was blocked")])
async def test_permanent_failure_is_forgotten_and_others_continue(bot, error):
    await _row(1, due_hours_ago=0.2)
    await _row(2)
    bot.delete_message.side_effect = [error, True]
    await delete_due_messages()
    assert bot.delete_message.await_count == 2
    assert await _left() == []


@pytest.mark.asyncio
async def test_temporary_failure_is_retried_and_does_not_block_others(bot):
    await _row(1, due_hours_ago=0.2)
    await _row(2)
    bot.delete_message.side_effect = [TimedOut(), True]
    await delete_due_messages()
    assert await _left() == [1]

    bot.delete_message.side_effect = None
    await delete_due_messages()
    assert await _left() == []


@pytest.mark.asyncio
async def test_no_bot_is_created_when_nothing_is_due():
    await _row(1, due_hours_ago=-1)
    with patch.object(message_deletion, "create_bot") as create_bot:
        await delete_due_messages()
    create_bot.assert_not_called()


@pytest.mark.asyncio
async def test_gives_up_after_telegram_limit(bot):
    await _row(1, due_hours_ago=24.5, sent_hours_ago=48.5)
    await delete_due_messages()
    bot.delete_message.assert_not_awaited()
    assert await _left() == []


@pytest.mark.asyncio
async def test_schedule_never_raises():
    with patch.object(message_deletion, "telegram_message_deletion_repository") as repo:
        repo.create = AsyncMock(side_effect=RuntimeError("database is locked"))
        await schedule_deletion("42", 1, timedelta(hours=24))


@pytest.mark.asyncio
async def test_loop_survives_errors_and_hides_the_token(caplog):
    second_run = asyncio.Event()
    calls = []

    async def run():
        calls.append(1)
        if len(calls) == 1:
            raise InvalidToken("The token `123:SECRET` was rejected by the server.")
        second_run.set()

    with (
        patch.object(message_deletion, "delete_due_messages", run),
        patch.object(message_deletion, "_FIRST_RUN_DELAY_SECONDS", 0),
        patch.object(message_deletion.settings, "MESSAGE_DELETION_INTERVAL_SECONDS", 0),
        caplog.at_level(logging.WARNING),
    ):
        task = asyncio.create_task(run_deletion_loop())
        await asyncio.wait_for(second_run.wait(), timeout=5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert "InvalidToken" in caplog.text
    assert "SECRET" not in caplog.text


def test_web_app_runs_the_loop_and_stops_it():
    from src.api.main import create_app

    events = []

    async def loop():
        events.append("started")
        try:
            await asyncio.Event().wait()
        finally:
            events.append("stopped")

    with patch("src.api.main.run_deletion_loop", loop), TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200
        assert events == ["started"]
    assert events == ["started", "stopped"]
