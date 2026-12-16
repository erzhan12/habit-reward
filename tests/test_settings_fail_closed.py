"""YER-240: settings.py fails closed on DEBUG and SECRET_KEY.

Each case imports the real settings module in a fresh interpreter, because the
values are read once at import time.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from src.habit_reward_project.secret_key import secret_key_problem

ROOT = Path(__file__).resolve().parents[1]
STRONG_KEY = "k3y-" + "abcdefghij" * 5
PROBE = (
    "import src.habit_reward_project.settings as s; "
    "print('DEBUG', s.DEBUG); print('KEY_OK', s.SECRET_KEY == %r)" % STRONG_KEY
)


def run_settings(**env: str) -> subprocess.CompletedProcess[str]:
    base = {
        "PATH": os.environ.get("PATH", ""),
        # Do not read a developer's local .env (settings.py skips it under pytest).
        "PYTEST_RUNNING": "1",
    }
    return subprocess.run(
        [sys.executable, "-c", PROBE],
        cwd=ROOT, env={**base, **env}, capture_output=True, text=True, check=False,
    )


def test_debug_defaults_to_false_with_strong_key() -> None:
    result = run_settings(SECRET_KEY=STRONG_KEY)
    assert result.returncode == 0, result.stderr
    assert "DEBUG False" in result.stdout
    assert "KEY_OK True" in result.stdout


@pytest.mark.parametrize("debug", ["False", "True"])
def test_missing_secret_key_refuses_to_start(debug: str) -> None:
    result = run_settings(DEBUG=debug)
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert "SECRET_KEY is not set" in result.stderr


@pytest.mark.parametrize(
    "weak",
    [
        "tiny-kq7",
        "django-insecure-" + "a1b2c3d4e5" * 5,
        "your-very-secret-key-at-least-50-characters-long-change-this",
        "ab" * 30,
    ],
)
def test_weak_secret_key_refused_without_debug(weak: str) -> None:
    result = run_settings(SECRET_KEY=weak)
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert weak not in result.stderr


def test_weak_secret_key_only_warns_with_explicit_debug() -> None:
    result = run_settings(SECRET_KEY="dev-key", DEBUG="True")
    assert result.returncode == 0, result.stderr
    assert "DEBUG True" in result.stdout
    assert "RuntimeWarning" in result.stderr


def test_secret_key_problem_accepts_generated_key() -> None:
    from django.core.management.utils import get_random_secret_key

    assert secret_key_problem(get_random_secret_key()) is None
