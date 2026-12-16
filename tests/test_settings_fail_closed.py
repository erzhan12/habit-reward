"""YER-240: settings.py fails closed on DEBUG and SECRET_KEY.

Each case imports the real settings module in a fresh interpreter, because the
values are read once at import time.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from src.habit_reward_project.secret_key import (
    KNOWN_PLACEHOLDERS,
    MIN_LENGTH,
    PLACEHOLDER_MARKERS,
    secret_key_problem,
)

ROOT = Path(__file__).resolve().parents[1]
STRONG_KEY = "k3y-" + "abcdefghij" * 5
PROBE = (
    "import src.habit_reward_project.settings as s; "
    "print('DEBUG', s.DEBUG); print('KEY_OK', s.SECRET_KEY == %r)" % STRONG_KEY
)


def run_settings(**env: str) -> subprocess.CompletedProcess[str]:
    # Inherit the environment (HOME, VIRTUAL_ENV, ...) minus what is under test.
    drop = {"SECRET_KEY", "DEBUG", "DATABASE_URL"}
    base = {
        **{k: v for k, v in os.environ.items() if k not in drop},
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
@pytest.mark.parametrize("key", [None, "   "])
def test_missing_secret_key_refuses_to_start(debug: str, key: str | None) -> None:
    result = run_settings(DEBUG=debug, **({} if key is None else {"SECRET_KEY": key}))
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert "SECRET_KEY is not set" in result.stderr


def test_weak_secret_key_refused_without_debug() -> None:
    weak = "tiny-kq7"
    result = run_settings(SECRET_KEY=weak)
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert weak not in result.stderr


def test_dollar_prefixed_key_is_used_verbatim() -> None:
    """env() would read a leading '$' as a variable reference; settings must not."""
    key = "$" + "abcdefghij" * 5
    probe = "import src.habit_reward_project.settings as s; print(s.SECRET_KEY == %r)" % key
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=ROOT,
        env={
            **{k: v for k, v in os.environ.items() if k not in {"DEBUG", "DATABASE_URL"}},
            "PYTEST_RUNNING": "1",
            "SECRET_KEY": key,
        },
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "True"


INSECURE_DEV_KEY = "django-insecure-" + "a1b2c3d4e5" * 5


def test_insecure_dev_key_warns_with_debug() -> None:
    result = run_settings(SECRET_KEY=INSECURE_DEV_KEY, DEBUG="True")
    assert result.returncode == 0, result.stderr
    assert "RuntimeWarning" in result.stderr


def test_insecure_dev_key_refused_without_debug() -> None:
    result = run_settings(SECRET_KEY=INSECURE_DEV_KEY)
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert INSECURE_DEV_KEY not in result.stderr


def test_key_from_dotenv_file_is_used(tmp_path: Path) -> None:
    """Local dev and the container read SECRET_KEY from .env, not the process env."""
    project = tmp_path / "proj"
    shutil.copytree(ROOT / "src" / "habit_reward_project", project / "src" / "habit_reward_project")
    (project / "src" / "__init__.py").write_text("")
    (project / ".env").write_text(f"SECRET_KEY={STRONG_KEY}\n")
    result = subprocess.run(
        [sys.executable, "-c", PROBE],
        cwd=project,
        env={k: v for k, v in os.environ.items() if k not in {"SECRET_KEY", "DEBUG", "PYTEST_RUNNING"}},
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "DEBUG False" in result.stdout
    assert "KEY_OK True" in result.stdout


def test_settings_test_imports_without_env() -> None:
    result = subprocess.run(
        [sys.executable, "-c", "import src.habit_reward_project.settings_test as s; print(s.DEBUG)"],
        cwd=ROOT,
        env={
            **{k: v for k, v in os.environ.items() if k not in {"SECRET_KEY", "DEBUG"}},
            "PYTEST_RUNNING": "1",
        },
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "True"


def test_weak_secret_key_only_warns_with_explicit_debug() -> None:
    result = run_settings(SECRET_KEY="dev-key", DEBUG="True")
    assert result.returncode == 0, result.stderr
    assert "DEBUG True" in result.stdout
    assert "RuntimeWarning" in result.stderr


def test_secret_key_problem_accepts_generated_key() -> None:
    from django.core.management.utils import get_random_secret_key

    assert secret_key_problem(get_random_secret_key()) is None


@pytest.mark.parametrize("value", [None, "", "   "])
def test_secret_key_problem_unset(value: str | None) -> None:
    assert secret_key_problem(value) == "SECRET_KEY is not set"


def test_secret_key_problem_length_boundary() -> None:
    assert "shorter" in secret_key_problem("abcdefghij" * 4 + "abcdefghi")  # 49
    assert secret_key_problem("abcdefghij" * 5) is None  # 50


def test_secret_key_problem_padding_does_not_count() -> None:
    assert "shorter" in secret_key_problem("abcdefghij" + " " * 60)


def test_secret_key_problem_unique_characters_boundary() -> None:
    assert "unique" in secret_key_problem("abcd" * 15)
    assert secret_key_problem("abcde" * 12) is None


def test_secret_key_problem_insecure_prefix() -> None:
    assert "django-insecure-" in secret_key_problem("django-insecure-" + "a1b2c3d4e5" * 5)


@pytest.mark.parametrize("placeholder", sorted(KNOWN_PLACEHOLDERS))
def test_secret_key_problem_known_placeholders(placeholder: str) -> None:
    assert secret_key_problem(placeholder) == "SECRET_KEY is a placeholder value"


@pytest.mark.parametrize("marker", PLACEHOLDER_MARKERS)
def test_secret_key_problem_markers_any_case(marker: str) -> None:
    padded = "q7w8e9r0t1" * (MIN_LENGTH // 10) + marker.upper()
    assert secret_key_problem(padded) == "SECRET_KEY is a placeholder value"


def test_secret_key_problem_rejects_shipped_example_values() -> None:
    for name in (".env.example", ".env.caddy.example"):
        for line in (ROOT / name).read_text().splitlines():
            if line.startswith("SECRET_KEY="):
                assert secret_key_problem(line.split("=", 1)[1]) is not None, name
