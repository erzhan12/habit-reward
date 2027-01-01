"""Test settings for habit_reward_project - uses SQLite instead of PostgreSQL."""

import os

# YER-240: settings.py fails closed (DEBUG off, no SECRET_KEY default). Tests
# keep the old behaviour without any env setup: DEBUG on at import time (dev
# URLs, Vite dev mode) and a fixed, test-only key. Variables already set in
# the process win over these; these win over a local .env (read_env in
# settings.py only fills what is still unset).
os.environ.setdefault('DEBUG', 'True')
os.environ.setdefault('SECRET_KEY', 'test-only-not-secret-' + 'x' * 40)
# The API checks its own key and CORS list when the app is created, and
# pytest-django turns DEBUG off by then (issue #200).
os.environ.setdefault('API_SECRET_KEY', 'test-only-not-secret-api-' + 'x' * 40)
os.environ.setdefault('API_CORS_ORIGINS', '')

from .settings import *  # noqa: E402, F403

# Override database to use SQLite for tests
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

# Disable HTTPS enforcement in tests
SECURE_SSL_REDIRECT = False
