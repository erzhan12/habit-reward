"""Main Telegram bot application."""
# ruff: noqa: E402

import os

import django

# Configure Django before any imports that use Django models
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'src.habit_reward_project.settings')
django.setup()

# isort: split
import logging

from telegram import Update
from telegram.ext import Application, CommandHandler

from src.bot.error_handler import register_error_handler
from src.bot.handlers.backdate_handler import backdate_conversation
from src.bot.handlers.command_handlers import help_command, start_command
from src.bot.handlers.habit_done_handler import habit_done_conversation
from src.bot.handlers.habit_management_handler import (
    add_habit_conversation,
    edit_habit_conversation,
    remove_habit_conversation,
)
from src.bot.handlers.habit_revert_handler import habit_revert_conversation
from src.bot.handlers.menu_handler import get_menu_handlers
from src.bot.handlers.reward_handlers import (
    add_reward_conversation,
    claim_reward_conversation,
    claimed_rewards_command,
    edit_reward_conversation,
    list_rewards_command,
    my_rewards_command,
    toggle_reward_conversation,
)
from src.bot.handlers.settings_handler import settings_conversation
from src.bot.handlers.streak_handler import streaks_command
from src.bot.job_queue import IsolatedJobQueue
from src.bot.message_utils import cancel_pending_deletions
from src.utils.logging import setup_logging

# Configure logging
setup_logging()
logger = logging.getLogger(__name__)


async def _cancel_pending_message_deletions(application: Application) -> None:
    """Cancel fire-and-forget message cleanup tasks during application shutdown."""
    cancelled_count = cancel_pending_deletions()
    if cancelled_count:
        logger.info("🛑 Cancelled %d pending message deletion task(s) during shutdown", cancelled_count)


def main():
    """Run the bot in polling mode (for development).

    Note: In production, use webhook mode via Django ASGI server.
    This polling mode is kept for local development without webhooks.
    """
    # Initialize Django for development mode
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'src.habit_reward_project.settings')
    import django
    django.setup()

    # Import settings after Django setup
    from django.conf import settings

    # Create application
    application = (
        Application.builder()
        .token(settings.TELEGRAM_BOT_TOKEN)
        .job_queue(IsolatedJobQueue())
        .post_shutdown(_cancel_pending_message_deletions)
        .build()
    )

    # Add handlers
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))

    # Add conversation handler for habit_done
    application.add_handler(habit_done_conversation)
    application.add_handler(habit_revert_conversation)
    application.add_handler(backdate_conversation)

    # Add habit management conversation handlers
    application.add_handler(add_habit_conversation)
    application.add_handler(edit_habit_conversation)
    application.add_handler(remove_habit_conversation)

    # Add reward handlers
    application.add_handler(CommandHandler("list_rewards", list_rewards_command))
    application.add_handler(CommandHandler("my_rewards", my_rewards_command))
    application.add_handler(CommandHandler("claimed_rewards", claimed_rewards_command))
    application.add_handler(claim_reward_conversation)
    application.add_handler(add_reward_conversation)
    application.add_handler(edit_reward_conversation)
    application.add_handler(toggle_reward_conversation)

    # Add streak handler
    application.add_handler(CommandHandler("streaks", streaks_command))

    # Add settings handler
    application.add_handler(settings_conversation)

    # Register web login callback handler in group 1
    from src.bot.handlers.web_login_handler import web_login_handler
    application.add_handler(web_login_handler, group=1)

    # Register menu callbacks in group 1 (after conversation handlers in group 0)
    # This ensures conversation handlers take precedence when active
    for handler in get_menu_handlers():
        application.add_handler(handler, group=1)

    register_error_handler(application)

    # Streak freeze burn job (feature 0048); the JobQueue starts with run_polling.
    from src.bot.freeze_scheduler import register_freeze_jobs
    register_freeze_jobs(application)

    # Start the bot in polling mode (development)
    logger.info("🤖 Running bot in POLLING mode (development)")
    logger.info("ℹ️ For production, use: uvicorn src.habit_reward_project.asgi:application")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
