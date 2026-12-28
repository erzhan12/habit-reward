"""Startup must not import the Telegram bot stack; the first webhook request does."""

import json
import os
import subprocess
import sys
from unittest.mock import AsyncMock

import pytest
from django.test import AsyncClient

_PROBE = """
import sys
import asgi
from django.urls import get_resolver, reverse

get_resolver().url_patterns
print("webhook_handler_loaded=%s" % ("src.bot.webhook_handler" in sys.modules))
print("webhook_view=%s" % reverse("telegram_webhook"))
"""


def test_startup_and_urlconf_do_not_import_webhook_handler():
    env = dict(os.environ)
    env["DJANGO_SETTINGS_MODULE"] = "src.habit_reward_project.settings"
    env["TELEGRAM_WEBHOOK_URL"] = "https://example.invalid/webhook/telegram"
    result = subprocess.run(
        [sys.executable, "-c", _PROBE],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    assert "webhook_handler_loaded=False" in result.stdout
    assert "webhook_view=/webhook/telegram" in result.stdout


@pytest.mark.asyncio
async def test_first_webhook_request_registers_handlers(monkeypatch):
    from src.bot import webhook_handler

    monkeypatch.setattr(webhook_handler, "_initialized", False)
    monkeypatch.setattr(webhook_handler, "_handlers_registered", False)
    app_class = type(webhook_handler.application)
    monkeypatch.setattr(app_class, "initialize", AsyncMock())
    monkeypatch.setattr(app_class, "process_update", AsyncMock())
    job_queue = webhook_handler.application.job_queue
    if job_queue:
        monkeypatch.setattr(type(job_queue), "start", AsyncMock())
    registered = []
    monkeypatch.setattr(
        webhook_handler,
        "setup_handlers_sync",
        lambda: registered.append(True),
    )

    client = AsyncClient()
    response = await client.post(
        "/webhook/telegram",
        data=json.dumps({"update_id": 1}),
        content_type="application/json",
    )

    assert response.status_code == 200
    assert registered == [True]
    assert webhook_handler._handlers_registered is True

    # A second update must not register the handlers again.
    response = await client.post(
        "/webhook/telegram",
        data=json.dumps({"update_id": 2}),
        content_type="application/json",
    )
    assert response.status_code == 200
    assert registered == [True]


@pytest.mark.asyncio
async def test_webhook_get_is_rejected_without_csrf_failure():
    response = await AsyncClient().get("/webhook/telegram")
    assert response.status_code == 400
