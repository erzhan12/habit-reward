"""Prepare the database and serve the app from a single Python process.

Usage:
    python manage.py start_web --host 0.0.0.0 --port 8000

Default command of the production image. Loading Django and the bot handlers
takes seconds on the droplet, and the site is down meanwhile, so migrations,
the superuser check and uvicorn share one process instead of one each.
"""

import asyncio
import logging
import os
import threading
import time

import uvicorn
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connections
from telegram import Bot

from src.api.config import api_settings

logger = logging.getLogger(__name__)

# Seconds to wait before each attempt to register the Telegram webhook.
WEBHOOK_ATTEMPT_DELAYS = (0, 5, 30, 120)

# Without a limit uvicorn waits for unfinished requests until Docker kills the
# container 10 seconds after the stop signal, which prolongs the downtime.
GRACEFUL_SHUTDOWN_SECONDS = 3


def ensure_superuser() -> None:
    """Create the superuser from DJANGO_SUPERUSER_* if it does not exist yet."""
    username = os.environ.get("DJANGO_SUPERUSER_USERNAME")
    email = os.environ.get("DJANGO_SUPERUSER_EMAIL")
    password = os.environ.get("DJANGO_SUPERUSER_PASSWORD")
    if not (username and email and password):
        return

    user_model = get_user_model()
    if user_model.objects.filter(username=username).exists():
        logger.info("Superuser already exists")
        return
    user_model.objects.create_superuser(username, email, password)
    logger.info("Superuser created")


async def _set_webhook(url: str) -> None:
    bot = Bot(settings.TELEGRAM_BOT_TOKEN)
    if (await bot.get_webhook_info()).url == url:
        logger.info("Telegram webhook already set to %s", url)
        return
    await bot.set_webhook(url=url)
    logger.info("Telegram webhook set to %s", url)


def register_webhook(url: str) -> None:
    """Point Telegram at this deployment, retrying if Telegram is unreachable."""
    for delay in WEBHOOK_ATTEMPT_DELAYS:
        time.sleep(delay)
        try:
            asyncio.run(_set_webhook(url))
            return
        except Exception as error:
            # Type only: the message of an HTTP error can contain the bot token.
            logger.warning("Setting the Telegram webhook failed: %s", type(error).__name__)
    logger.error("Telegram webhook was not set; run `python manage.py set_webhook`")


class Command(BaseCommand):
    """Run migrations, ensure the superuser, then serve with uvicorn."""

    help = "Prepare the database and serve the web app, API and bot webhook"

    def add_arguments(self, parser):
        """Add the listen address options."""
        parser.add_argument("--host", default="127.0.0.1")
        parser.add_argument("--port", type=int, default=8000)

    def handle(self, *args, **options):
        """Execute the command."""
        # create_app() checks this too, but only after the migrations have run.
        api_settings.check_startup(debug=settings.DEBUG)
        call_command("migrate", interactive=False)
        ensure_superuser()
        connections.close_all()

        if settings.TELEGRAM_WEBHOOK_URL:
            # In the background: a slow Telegram API must not delay the site.
            threading.Thread(
                target=register_webhook,
                args=(settings.TELEGRAM_WEBHOOK_URL,),
                name="telegram-webhook",
                daemon=True,
            ).start()

        uvicorn.run(
            "asgi:app",
            host=options["host"],
            port=options["port"],
            timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
        )
