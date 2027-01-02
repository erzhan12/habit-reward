"""The JobQueue as production starts it: inside the first webhook request (issue #211).

Sync-only middleware makes Django run the async webhook view through ``async_to_sync``.
The scheduler starts during that request and its timers copy the request's context, which
holds an executor that quits when the request ends.
"""

import asyncio
import json
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from asgiref.sync import sync_to_async
from asgiref.testing import ApplicationCommunicator
from django.core.asgi import get_asgi_application
from telegram.ext import Application, ExtBot, JobQueue

from src.bot import error_handler, freeze_scheduler, webhook_handler
from src.core.models import Habit, HabitFreezeEvent, HabitLog, User

TODAY = date(2026, 11, 18)


def _habit_with_due_freeze() -> Habit:
    user = User.objects.create_user(username="tg_2110001", telegram_id="2110001", name="J", language="en")
    habit = Habit.objects.create(user=user, name="Walk", weight=0)
    Habit.objects.filter(pk=habit.pk).update(freeze_count=1)
    HabitLog.objects.create(user=user, habit=habit, streak_count=1, habit_weight=0,
                            total_weight_applied=80.0, last_completed_date=TODAY - timedelta(days=2))
    return habit


async def _post_webhook(update_id: int) -> int:
    """POST an update through the real ASGI handler and middleware; return the status."""
    body = json.dumps({"update_id": update_id}).encode()
    http = ApplicationCommunicator(get_asgi_application(), {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "path": "/webhook/telegram",
        "query_string": b"",
        "headers": [(b"host", b"localhost"), (b"content-type", b"application/json")],
    })
    await http.send_input({"type": "http.request", "body": body})
    start = await http.receive_output(5)
    await http.receive_output(5)
    await http.wait(5)
    return start["status"]


@pytest_asyncio.fixture
async def webhook_app(monkeypatch):
    """The production application, not initialized yet, with Telegram calls mocked.

    ``errors`` collects what reached ``process_error``; the freeze job starts ``first``
    seconds after the first webhook request (60 in production).
    """
    app = webhook_handler.application
    job_queue = app.job_queue
    for job in job_queue.jobs():  # other tests share this application
        job.schedule_removal()

    monkeypatch.setattr(webhook_handler, "_initialized", False)
    monkeypatch.setattr(webhook_handler, "_handlers_registered", True)
    monkeypatch.setattr(type(app), "initialize", AsyncMock())
    process_update = AsyncMock()
    monkeypatch.setattr(type(app), "process_update", process_update)
    monkeypatch.setattr("src.services.freeze_service.get_user_today", lambda tz="UTC": TODAY)

    state = SimpleNamespace(
        app=app, errors=[], done=asyncio.Event(), first=0.3, process_update=process_update
    )

    async def notice_sent(*args, **kwargs):
        state.done.set()

    state.send_message = AsyncMock(side_effect=notice_sent)
    monkeypatch.setattr(ExtBot, "send_message", state.send_message)

    real_process_error = Application.process_error

    async def process_error(self, update, error, *args, **kwargs):
        state.errors.append(error)
        result = await real_process_error(self, update, error, *args, **kwargs)
        state.done.set()
        return result

    monkeypatch.setattr(type(app), "process_error", process_error)

    real_run_repeating = JobQueue.run_repeating

    def run_soon(self, callback, **kwargs):
        return real_run_repeating(self, callback, **{**kwargs, "first": state.first})

    monkeypatch.setattr(type(job_queue), "run_repeating", run_soon)

    yield state

    for job in job_queue.jobs():
        job.schedule_removal()
    await job_queue.stop()


async def _assert_freeze_burned(state, habit) -> None:
    assert state.errors == []
    spent = await sync_to_async(list)(
        HabitFreezeEvent.objects.filter(habit=habit, event_type="spent").values_list("covered_date", flat=True)
    )
    assert spent == [TODAY - timedelta(days=1)]
    state.send_message.assert_awaited_once()
    assert state.send_message.await_args.kwargs["chat_id"] == "2110001"


@pytest.mark.asyncio
async def test_freeze_job_burns_after_the_webhook_request_that_started_it(webhook_app):
    habit = await sync_to_async(_habit_with_due_freeze)()
    assert await _post_webhook(1) == 200
    await asyncio.wait_for(webhook_app.done.wait(), 10)
    await _assert_freeze_burned(webhook_app, habit)


@pytest.mark.asyncio
async def test_freeze_job_survives_a_job_added_by_a_later_request(webhook_app):
    """``run_once`` from a handler re-arms the scheduler's timer in that request's context."""
    habit = await sync_to_async(_habit_with_due_freeze)()
    webhook_app.first = 0.6
    assert await _post_webhook(1) == 200

    async def schedule_from_handler(update):
        async def noop(context):
            pass

        webhook_app.app.job_queue.run_once(noop, when=300)

    webhook_app.process_update.side_effect = schedule_from_handler
    assert await _post_webhook(2) == 200
    await asyncio.wait_for(webhook_app.done.wait(), 10)
    await _assert_freeze_burned(webhook_app, habit)


@pytest.mark.asyncio
async def test_failing_job_is_logged_with_its_name(webhook_app, monkeypatch):
    monkeypatch.setattr(webhook_app.app, "error_handlers", {})
    error_handler.register_error_handler(webhook_app.app)
    boom = RuntimeError("boom")
    monkeypatch.setattr(freeze_scheduler.freeze_service, "burn_due_freezes", AsyncMock(side_effect=boom))

    with patch.object(error_handler, "logger") as log:
        assert await _post_webhook(1) == 200
        await asyncio.wait_for(webhook_app.done.wait(), 10)

    log.error.assert_called_once()
    assert freeze_scheduler.JOB_NAME in log.error.call_args.args[1]
    assert log.error.call_args.kwargs["exc_info"] is boom
