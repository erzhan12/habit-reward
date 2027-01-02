"""Bot error handler and its registration in both start modes (issue #211)."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from telegram import Update

from src.bot import error_handler, webhook_handler
from src.bot import main as bot_main
from src.bot.error_handler import log_error
from src.bot.job_queue import IsolatedJobQueue


@pytest.mark.asyncio
async def test_update_error_names_update_and_user_without_message_text():
    update = Mock(spec=Update)
    update.update_id = 77
    update.effective_user = SimpleNamespace(id=2110002)
    update.effective_message = SimpleNamespace(text="private words")
    error = ValueError("bad")

    with patch.object(error_handler, "logger") as log:
        await log_error(update, SimpleNamespace(job=None, error=error))

    log.error.assert_called_once_with(
        "❌ Unhandled error in %s", "update 77 from user 2110002", exc_info=error
    )


@pytest.mark.asyncio
async def test_error_without_update_or_job_is_logged():
    error = ValueError("bad")
    with patch.object(error_handler, "logger") as log:
        await log_error(None, SimpleNamespace(job=None, error=error))
    log.error.assert_called_once_with("❌ Unhandled error in %s", "the bot application", exc_info=error)


def test_webhook_mode_registers_error_handler_and_isolated_queue(monkeypatch):
    app = webhook_handler.application
    monkeypatch.setattr(app, "handlers", {})
    monkeypatch.setattr(app, "error_handlers", {})
    monkeypatch.setattr(app, "_conversation_handler_conversations", {})
    webhook_handler.setup_handlers_sync()
    assert log_error in app.error_handlers
    assert isinstance(app.job_queue, IsolatedJobQueue)


def test_polling_mode_registers_error_handler_and_isolated_queue():
    with patch("telegram.ext.Application.run_polling", autospec=True) as run_polling:
        bot_main.main()
    app = run_polling.call_args.args[0]
    assert log_error in app.error_handlers
    assert isinstance(app.job_queue, IsolatedJobQueue)
