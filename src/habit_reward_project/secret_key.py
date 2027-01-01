"""Strength rules for SECRET_KEY (YER-240) and API_SECRET_KEY (issue #200).

Shared by settings.py, src/api/config.py and scripts/write_env_file.py.
Standard library only: the deploy runner loads this file by path, without
installing the project's dependencies.
"""

from __future__ import annotations

# Same thresholds as Django's security.W009 check (django/core/checks/security/base.py).
MIN_LENGTH = 50
MIN_UNIQUE_CHARACTERS = 5
INSECURE_PREFIX = "django-insecure-"

# Placeholders that shipped in this repository's examples, CI and old defaults.
# Most also match a marker below; listing them exactly is defence in depth in
# case a marker is ever relaxed.
KNOWN_PLACEHOLDERS: frozenset[str] = frozenset(
    {
        "your-very-secret-key-at-least-50-characters-long-change-this",
        "django-insecure-development-key-CHANGE-IN-PRODUCTION",
        "test-secret-key-for-ci",
        "your-secret-key-generate-with-python-django-command",
    }
)
# Matched case-insensitively anywhere in the key (docs use several variants).
PLACEHOLDER_MARKERS: tuple[str, ...] = (
    "change-this",
    "change-in-production",
    "changeme",
    "your-secret-key",
    "secret-key-here",
    "generate-with",
)


def secret_key_problem(value: str | None, name: str = "SECRET_KEY") -> str | None:
    """Return why ``value`` is not a safe secret key, or None if it is.

    ``name`` is the environment variable to name in the reason.
    The reason never contains the value itself, so it is safe to log.
    """
    if value is None or not value.strip():
        return f"{name} is not set"
    # Judge the key without padding, so spaces cannot make a short key "long".
    value = value.strip()
    lowered = value.lower()
    if value in KNOWN_PLACEHOLDERS or any(m in lowered for m in PLACEHOLDER_MARKERS):
        return f"{name} is a placeholder value"
    if value.startswith(INSECURE_PREFIX):
        return f"{name} starts with {INSECURE_PREFIX!r} (a generated development key)"
    if len(value) < MIN_LENGTH:
        return f"{name} is shorter than {MIN_LENGTH} characters"
    if len(set(value)) < MIN_UNIQUE_CHARACTERS:
        return f"{name} has fewer than {MIN_UNIQUE_CHARACTERS} unique characters"
    return None
