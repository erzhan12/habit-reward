"""Application-wide error handler for updates and JobQueue jobs."""

from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import Application, ContextTypes

logger = logging.getLogger(__name__)


async def log_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Log an unhandled error with what caused it; never the message text."""
    if context.job is not None:
        source = f"job {context.job.name}"
    elif isinstance(update, Update):
        user = update.effective_user
        source = f"update {update.update_id} from user {user.id if user else 'unknown'}"
    else:
        source = "the bot application"
    logger.error("❌ Unhandled error in %s", source, exc_info=context.error)


def register_error_handler(application: Application) -> None:
    """Without a handler PTB logs a generic message that does not name the job or update."""
    application.add_error_handler(log_error)
