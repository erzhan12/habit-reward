"""Test settings for habit_reward_project - uses SQLite instead of PostgreSQL."""

import os

# YER-240: settings.py fails closed (DEBUG off, no SECRET_KEY default). Tests
# keep the old behaviour without any env setup: DEBUG on at import time (dev
# URLs, Vite dev mode) and a fixed, test-only key. Real env values (and a
# local .env, which settings.py reads into os.environ) still win.
os.environ.setdefault('DEBUG', 'True')
os.environ.setdefault('SECRET_KEY', 'test-only-not-secret-' + 'x' * 40)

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
