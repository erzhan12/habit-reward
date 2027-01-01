"""The API refuses to start with an unsafe API_SECRET_KEY or CORS list (issue #200)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured

from src.api.config import APISettings

ROOT = Path(__file__).resolve().parents[2]
STRONG_KEY = "k3y-" + "abcdefghij" * 5
WEAK_KEYS = ["tiny-kq7", "ab" * 30, "changeme-" + "a1b2c3d4e5" * 5]


def make(**values: str) -> APISettings:
    # Explicit values beat the process env; _env_file=None skips a local .env.
    return APISettings(_env_file=None, **{"api_secret_key": STRONG_KEY, "api_cors_origins": "", **values})


@pytest.mark.parametrize("key", ["", "   "])
def test_missing_key_refused_without_debug(key: str) -> None:
    with pytest.raises(ImproperlyConfigured, match="^API_SECRET_KEY is not set"):
        make(api_secret_key=key).check_startup(debug=False)


@pytest.mark.parametrize("key", WEAK_KEYS)
def test_weak_key_refused_without_echoing_it(key: str) -> None:
    with pytest.raises(ImproperlyConfigured, match="^API_SECRET_KEY ") as exc:
        make(api_secret_key=key).check_startup(debug=False)
    assert key not in str(exc.value)


@pytest.mark.parametrize("key", ["", *WEAK_KEYS])
def test_unsafe_key_only_warns_with_debug(key: str) -> None:
    with pytest.warns(RuntimeWarning, match="API_SECRET_KEY"):
        make(api_secret_key=key).check_startup(debug=True)


def test_strong_key_is_accepted_and_used() -> None:
    config = make()
    config.check_startup(debug=False)
    assert config.get_secret_key() == STRONG_KEY


def test_development_fallback_key_is_stable_within_the_process() -> None:
    key = make(api_secret_key="").get_secret_key()
    assert len(key) > 30
    assert make(api_secret_key=" ").get_secret_key() == key


def test_no_cors_origins_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("API_CORS_ORIGINS", raising=False)
    assert APISettings(_env_file=None).cors_origins_list == []


def test_cors_list_ignores_spaces_and_empty_items() -> None:
    config = make(api_cors_origins=" https://a.example, ,https://b.example:8443,")
    config.check_startup(debug=False)
    assert config.cors_origins_list == ["https://a.example", "https://b.example:8443"]


@pytest.mark.parametrize(
    "origins",
    [
        "*",
        "https://a.example,*",
        "a.example",
        "https://a.example/",
        "https://a.example/app",
        "https://A.example",
        "https://a.example:443",
        "http://a.example",
        "https://*.a.example",
        "https://a.example https://b.example",
    ],
)
def test_bad_cors_origins_refused_without_debug(origins: str) -> None:
    with pytest.raises(ImproperlyConfigured, match="API_CORS_ORIGINS"):
        make(api_cors_origins=origins).check_startup(debug=False)


def test_cors_wildcard_allowed_with_debug() -> None:
    make(api_cors_origins="*").check_startup(debug=True)


def _import_app(**env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", "import asgi; print('STARTED')"],
        cwd=ROOT,
        env={
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "src.habit_reward_project.settings",
            "PYTEST_RUNNING": "1",  # settings.py then skips a developer's local .env
            "SECRET_KEY": STRONG_KEY,
            "DEBUG": "False",
            "API_CORS_ORIGINS": "",
            **env,
        },
        capture_output=True, text=True, check=False,
    )


def test_app_does_not_start_without_key() -> None:
    # Empty, not removed: APISettings would read a removed one from a local .env.
    result = _import_app(API_SECRET_KEY="")
    assert result.returncode != 0
    assert "API_SECRET_KEY is not set" in result.stderr


def test_app_starts_with_strong_key() -> None:
    result = _import_app(API_SECRET_KEY=STRONG_KEY)
    assert result.returncode == 0, result.stderr
    assert "STARTED" in result.stdout
