"""The WebSocket rate limits are read from the environment (issue #191)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROBE = (
    "from src.realtime import websocket as w; "
    "print(w._RATE_LIMIT_MAX, w._RATE_LIMIT_WINDOW_SECONDS, "
    "w._MESSAGE_RATE_LIMIT, w._MESSAGE_RATE_WINDOW)"
)


def _run(**env: str) -> subprocess.CompletedProcess[str]:
    # websocket.py reads the settings at import time, so each case needs its own process.
    base = {k: v for k, v in os.environ.items() if not k.startswith("WEBSOCKET_")}
    return subprocess.run(
        [sys.executable, "-c", "import django; django.setup(); " + PROBE],
        cwd=ROOT,
        env={
            **base,
            "DJANGO_SETTINGS_MODULE": "src.habit_reward_project.settings_test",
            "PYTEST_RUNNING": "1",  # settings.py then skips a developer's local .env
            **env,
        },
        capture_output=True, text=True, check=False,
    )


def _limits(**env: str) -> str:
    result = _run(**env)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip().splitlines()[-1]


def test_defaults() -> None:
    assert _limits() == "10 60 10 60"


def test_environment_overrides() -> None:
    assert _limits(
        WEBSOCKET_CONNECTION_RATE_LIMIT="3",
        WEBSOCKET_CONNECTION_RATE_WINDOW="30",
        WEBSOCKET_MESSAGE_RATE_LIMIT="7",
        WEBSOCKET_MESSAGE_RATE_WINDOW="15",
    ) == "3 30 7 15"


@pytest.mark.parametrize(
    ("value", "error"),
    [("0", "ImproperlyConfigured"), ("-1", "ImproperlyConfigured"), ("abc", "ValueError")],
)
def test_invalid_value_stops_startup(value: str, error: str) -> None:
    result = _run(WEBSOCKET_MESSAGE_RATE_WINDOW=value)
    assert result.returncode != 0
    assert error in result.stderr
