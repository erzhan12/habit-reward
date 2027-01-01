"""Tests for the start_web management command (production container start)."""

import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command

from src.core.management.commands import start_web

WEBHOOK_URL = "https://example.com/webhook/telegram"


@pytest.fixture
def superuser_env(monkeypatch):
    """Superuser variables with quotes, which must be taken literally."""
    monkeypatch.setenv("DJANGO_SUPERUSER_USERNAME", "boss")
    monkeypatch.setenv("DJANGO_SUPERUSER_EMAIL", "boss@example.com")
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", "it's \"$x\" \\ #1")


@pytest.fixture
def bot():
    """Telegram bot whose webhook is not set yet."""
    with patch.object(start_web, "Bot") as bot_class, patch.object(start_web.time, "sleep"):
        instance = bot_class.return_value
        instance.get_webhook_info = AsyncMock(return_value=SimpleNamespace(url=""))
        instance.set_webhook = AsyncMock()
        yield instance


@pytest.mark.django_db
def test_superuser_created_once_with_literal_password(superuser_env, monkeypatch):
    start_web.ensure_superuser()
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", "changed")
    start_web.ensure_superuser()

    user = get_user_model().objects.get(username="boss")
    assert user.is_superuser
    assert user.check_password("it's \"$x\" \\ #1")


@pytest.mark.django_db
def test_superuser_skipped_without_password(superuser_env, monkeypatch):
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", "")
    start_web.ensure_superuser()
    assert not get_user_model().objects.filter(username="boss").exists()


def test_webhook_set_when_different(bot):
    start_web.register_webhook(WEBHOOK_URL)
    bot.set_webhook.assert_awaited_once_with(url=WEBHOOK_URL)


def test_webhook_left_alone_when_already_set(bot):
    bot.get_webhook_info.return_value = SimpleNamespace(url=WEBHOOK_URL)
    start_web.register_webhook(WEBHOOK_URL)
    bot.set_webhook.assert_not_awaited()


def test_webhook_retried_and_error_text_not_logged(bot, caplog):
    bot.set_webhook.side_effect = [RuntimeError("bot123:secret"), None]
    with patch.object(start_web.logger, "propagate", True), caplog.at_level(logging.INFO):
        start_web.register_webhook(WEBHOOK_URL)
    assert bot.set_webhook.await_count == 2
    assert "secret" not in caplog.text


def test_webhook_failure_does_not_raise(bot):
    bot.get_webhook_info.side_effect = RuntimeError
    start_web.register_webhook(WEBHOOK_URL)
    assert bot.get_webhook_info.await_count == len(start_web.WEBHOOK_ATTEMPT_DELAYS)


@pytest.fixture
def startup(settings):
    """The steps of start_web replaced with mocks that share one call log."""
    settings.TELEGRAM_WEBHOOK_URL = WEBHOOK_URL
    steps = Mock()
    with (
        patch.object(start_web, "call_command", steps.migrate),
        patch.object(start_web, "ensure_superuser", steps.superuser),
        patch.object(start_web, "connections", steps.connections),
        patch.object(start_web.threading, "Thread", steps.thread),
        patch.object(start_web.uvicorn, "run", steps.serve),
    ):
        yield steps


def test_startup_order(startup):
    call_command("start_web", host="0.0.0.0", port=9000)

    assert startup.mock_calls == [
        call.migrate("migrate", interactive=False),
        call.superuser(),
        call.connections.close_all(),
        call.thread(
            target=start_web.register_webhook,
            args=(WEBHOOK_URL,),
            name="telegram-webhook",
            daemon=True,
        ),
        call.thread().start(),
        call.serve(
            "asgi:app",
            host="0.0.0.0",
            port=9000,
            timeout_graceful_shutdown=start_web.GRACEFUL_SHUTDOWN_SECONDS,
        ),
    ]


def test_no_webhook_thread_without_url(startup, settings):
    settings.TELEGRAM_WEBHOOK_URL = None
    call_command("start_web")
    startup.thread.assert_not_called()
    startup.serve.assert_called_once()


def test_failed_migration_prevents_serving(startup):
    startup.migrate.side_effect = RuntimeError("migration failed")
    with pytest.raises(RuntimeError, match="migration failed"):
        call_command("start_web")
    startup.serve.assert_not_called()


def test_unsafe_api_key_stops_before_migrations(startup, monkeypatch):
    monkeypatch.setattr(start_web.api_settings, "api_secret_key", "")
    with pytest.raises(ImproperlyConfigured, match="API_SECRET_KEY"):
        call_command("start_web")
    assert startup.mock_calls == []


def test_missing_api_key_only_warns_with_debug(startup, settings, monkeypatch):
    settings.DEBUG = True
    monkeypatch.setattr(start_web.api_settings, "api_secret_key", "")
    with pytest.warns(RuntimeWarning, match="API_SECRET_KEY"):
        call_command("start_web")
    startup.migrate.assert_called_once()
    startup.serve.assert_called_once()
