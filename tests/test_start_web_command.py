"""Tests for the start_web management command (production container start)."""

import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from django.contrib.auth import get_user_model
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


@pytest.mark.parametrize("webhook_url", [None, WEBHOOK_URL])
def test_database_is_ready_before_serving(settings, webhook_url):
    settings.TELEGRAM_WEBHOOK_URL = webhook_url
    order = []

    def record(name):
        return lambda *args, **kwargs: order.append(name)

    with (
        patch.object(start_web, "call_command", side_effect=record("migrate")),
        patch.object(start_web, "ensure_superuser", side_effect=record("superuser")),
        patch.object(start_web, "connections"),
        patch.object(start_web.threading, "Thread") as thread,
        patch.object(start_web.uvicorn, "run", side_effect=record("serve")) as run,
    ):
        call_command("start_web", host="0.0.0.0", port=9000)

    assert order == ["migrate", "superuser", "serve"]
    assert thread.called is bool(webhook_url)
    assert run.call_args.args == ("asgi:app",)
    assert run.call_args.kwargs["host"] == "0.0.0.0"
    assert run.call_args.kwargs["port"] == 9000
