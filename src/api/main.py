"""FastAPI application factory and configuration."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from django.conf import settings
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.config import api_settings
from src.api.exceptions import setup_exception_handlers
from src.api.middleware.logging import LoggingMiddleware
from src.api.v1.routers import (
    analytics,
    auth,
    habit_logs,
    habits,
    rewards,
    streaks,
    users,
)
from src.bot.message_deletion import run_deletion_loop
from src.realtime.websocket import router as ws_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler for startup/shutdown events."""
    # Startup
    logger.info("Starting Habit Reward API")
    deletion_task = asyncio.create_task(run_deletion_loop())
    yield
    # Shutdown
    deletion_task.cancel()
    with suppress(asyncio.CancelledError):
        await deletion_task
    logger.info("Shutting down Habit Reward API")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application.

    Returns:
        Configured FastAPI application instance

    Raises:
        ImproperlyConfigured: If the API settings are unsafe and DEBUG is off.
    """
    api_settings.check_startup(debug=settings.DEBUG)

    app = FastAPI(
        title="Habit Reward API",
        description="REST API for the Habit Reward tracking system",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan
    )

    # No credentials: the API reads tokens and keys from headers, never cookies.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=api_settings.cors_origins_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Add custom logging middleware
    app.add_middleware(LoggingMiddleware)

    # Setup exception handlers
    setup_exception_handlers(app)

    # Include routers
    app.include_router(
        auth.router,
        prefix="/v1/auth",
        tags=["Authentication"]
    )
    app.include_router(
        users.router,
        prefix="/v1/users",
        tags=["Users"]
    )
    app.include_router(
        habits.router,
        prefix="/v1/habits",
        tags=["Habits"]
    )
    app.include_router(
        rewards.router,
        prefix="/v1/rewards",
        tags=["Rewards"]
    )
    app.include_router(
        habit_logs.router,
        prefix="/v1/habit-logs",
        tags=["Habit Logs"]
    )
    app.include_router(
        streaks.router,
        prefix="/v1/streaks",
        tags=["Streaks"]
    )
    app.include_router(
        analytics.router,
        prefix="/v1/analytics",
        tags=["Analytics"]
    )

    # WebSocket endpoint (no prefix — path defined in router as /ws/updates/)
    app.include_router(ws_router, tags=["WebSocket"])

    @app.get("/health", tags=["Health"])
    async def health_check():
        """Health check endpoint."""
        return {"status": "healthy", "version": "1.0.0"}

    return app


# Create the application instance
app = create_app()
