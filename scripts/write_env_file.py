#!/usr/bin/env python3
"""Write the production .env for docker-compose from environment variables (YER-239).

The deploy workflow passes secrets through ``env:``, never through ``${{ }}``
inside the script, so a value cannot break or inject into the shell. Each value
is written single-quoted: docker-compose then takes it literally, so ``#``,
``$`` and spaces (all possible in a Django secret key) survive intact. The
file is created with mode 0600.

Usage: python3 scripts/write_env_file.py <path>
"""

from __future__ import annotations

import importlib.util
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path


def _load_secret_key_rules(path: Path | None = None):
    """Load the SECRET_KEY rules settings.py uses, by path (stdlib only, no deps)."""
    if path is None:
        path = Path(__file__).resolve().parents[1] / "src" / "habit_reward_project" / "secret_key.py"
    if not path.is_file():
        raise SystemExit(f"::error::cannot load SECRET_KEY rules: {path} not found")
    spec = importlib.util.spec_from_file_location("habit_reward_secret_key", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"::error::cannot load SECRET_KEY rules from {path}")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        raise SystemExit(f"::error::cannot load SECRET_KEY rules from {path}: {exc}") from exc
    return module


secret_key_problem = _load_secret_key_rules().secret_key_problem

# Order of keys in the written file. Every key is written, empty or not; an
# empty value lets docker-compose.yml fall back to its ${VAR:-default}.
KEYS: tuple[str, ...] = (
    "SECRET_KEY",
    "DEBUG",
    "ALLOWED_HOSTS",
    "CSRF_TRUSTED_ORIGINS",
    "DATABASE_URL",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_WEBHOOK_URL",
    "DJANGO_SUPERUSER_USERNAME",
    "DJANGO_SUPERUSER_EMAIL",
    "DJANGO_SUPERUSER_PASSWORD",
    "DOCKER_REGISTRY",
    "DOCKER_IMAGE_NAME",
    "IMAGE_TAG",
    "DOMAIN",
    "LOG_LEVEL",
    "SUPPORTED_LANGUAGES",
    "STREAK_REDUCTION_RATE",
    "MIN_NO_REWARD_PROBABILITY",
    "API_SECRET_KEY",
    "API_CORS_ORIGINS",
    "AUTH_RATE_LIMIT",
    "AUTH_STATUS_RATE_LIMIT",
    "DASHBOARD_ACTION_RATE_LIMIT",
    "WEBSOCKET_CONNECTION_RATE_LIMIT",
    "WEBSOCKET_CONNECTION_RATE_WINDOW",
    "WEBSOCKET_MESSAGE_RATE_LIMIT",
    "WEBSOCKET_MESSAGE_RATE_WINDOW",
)

# Fixed canary line: the deploy checks that docker-compose reads it back as
# literally: quotes stripped, and '#', '$', space and '"' kept (Compose v1 did not).
QUOTE_CHECK_LINE = """COMPOSE_QUOTE_CHECK='ok#1 $x y"z'"""

# The app cannot run without these, so fail the deploy before touching the server.
REQUIRED: frozenset[str] = frozenset({"SECRET_KEY", "API_SECRET_KEY", "TELEGRAM_BOT_TOKEN"})

# Empty is allowed (docker-compose.yml has a default), but probably a missing secret.
WARN_IF_EMPTY: tuple[str, ...] = (
    "ALLOWED_HOSTS",
    "CSRF_TRUSTED_ORIGINS",
    "DJANGO_SUPERUSER_PASSWORD",
)


# Optional limits, from GitHub repository variables. A bad value would be noticed
# only after the container is replaced: the app would not start, or every
# rate-limited page would answer 500.
_RATE = (re.compile(r"[1-9][0-9]*/([1-9][0-9]*)?[smhd]"), "a rate such as 10/m")
_POSITIVE_INT = (re.compile(r"[1-9][0-9]*"), "a positive integer")
LIMIT_FORMATS: dict[str, tuple[re.Pattern[str], str]] = {
    "AUTH_RATE_LIMIT": _RATE,
    "AUTH_STATUS_RATE_LIMIT": _RATE,
    "DASHBOARD_ACTION_RATE_LIMIT": _RATE,
    "WEBSOCKET_CONNECTION_RATE_LIMIT": _POSITIVE_INT,
    "WEBSOCKET_CONNECTION_RATE_WINDOW": _POSITIVE_INT,
    "WEBSOCKET_MESSAGE_RATE_LIMIT": _POSITIVE_INT,
    "WEBSOCKET_MESSAGE_RATE_WINDOW": _POSITIVE_INT,
}


class EnvFileError(ValueError):
    """A value cannot be written safely, or a required one is missing."""


def quote(key: str, value: str) -> str:
    """Return ``value`` single-quoted for a docker-compose env file.

    Single quotes are literal in compose's env file format and cannot be
    escaped inside, so a value holding one (or a line break) is refused.
    """
    if "'" in value:
        raise EnvFileError(
            f"{key} contains a single quote ('), which the quoted .env cannot hold;"
            f" set the {key} secret to a value without one"
        )
    if value.endswith("\\"):
        # Compose reads \' as an escaped quote and the line never ends.
        raise EnvFileError(
            f"{key} ends with a backslash, which breaks the quoted .env;"
            f" set the {key} secret to a value that does not end with one"
        )
    if "\n" in value or "\r" in value:
        raise EnvFileError(f"{key} contains a line break inside the value")
    return f"'{value}'"


def render(env: Mapping[str, str]) -> str:
    # A secret pasted with a trailing newline is common and harmless: drop it.
    values = {key: env.get(key, "").rstrip("\r\n") for key in KEYS}
    missing = sorted(k for k in REQUIRED if not values[k].strip())
    if missing:
        raise EnvFileError(f"required values are empty: {', '.join(missing)}")
    # YER-240: settings.py refuses a weak key when DEBUG is off, so the app
    # would not start. Fail here, before the server is touched.
    problem = secret_key_problem(values["SECRET_KEY"])
    if problem:
        raise EnvFileError(
            f"{problem}; set the DJANGO_SECRET_KEY secret to a strong key (50+ characters)"
        )
    problem = secret_key_problem(values["API_SECRET_KEY"], "API_SECRET_KEY")
    if problem:
        raise EnvFileError(
            f"{problem}; set the API_SECRET_KEY secret to the output of: openssl rand -hex 32"
        )
    if values["API_SECRET_KEY"].strip() == values["SECRET_KEY"].strip():
        raise EnvFileError("API_SECRET_KEY must differ from the DJANGO_SECRET_KEY secret")
    if "*" in values["API_CORS_ORIGINS"]:
        raise EnvFileError("API_CORS_ORIGINS must list exact origins, not a wildcard")
    for key, (pattern, expected) in LIMIT_FORMATS.items():
        # Blank must become empty, or the docker-compose.yml default is not used.
        values[key] = values[key].strip()
        if values[key] and not pattern.fullmatch(values[key]):
            raise EnvFileError(f"the {key} variable must be {expected}")
    lines = [f"{key}={quote(key, values[key])}" for key in KEYS]
    return "\n".join([*lines, QUOTE_CHECK_LINE]) + "\n"


def empty_warnings(env: Mapping[str, str]) -> list[str]:
    """Keys from WARN_IF_EMPTY that are empty; names only, never values."""
    return [key for key in WARN_IF_EMPTY if not env.get(key, "").strip()]


def write(path: Path, content: str) -> None:
    """Write ``content`` to ``path`` with mode 0600, replacing any old file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.chmod(tmp, 0o600)  # in case a umask or ACL widened it
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)  # never leave a partial secrets file behind
        raise


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: write_env_file.py <path>", file=sys.stderr)
        return 2
    try:
        content = render(os.environ)
    except EnvFileError as exc:
        # Names the key only; never prints a value.
        print(f"::error::{exc}", file=sys.stderr)
        return 1
    for key in empty_warnings(os.environ):
        print(f"::warning::{key} is empty; docker-compose.yml default applies", file=sys.stderr)
    write(Path(argv[1]), content)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
