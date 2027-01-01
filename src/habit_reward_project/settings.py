"""
Django settings for habit_reward_project.

Generated for habit reward bot migration from Airtable to Django.
"""

import os
import warnings
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

from .secret_key import secret_key_problem

# Build paths inside the project
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Initialize environment variables
env = environ.Env(
    # YER-240: fail closed. DEBUG is off unless the environment turns it on,
    # and SECRET_KEY has no default (see the check below).
    DEBUG=(bool, False),
    DATABASE_URL=(str, f'sqlite:///{BASE_DIR}/db.sqlite3'),
)

# Read .env file if it exists, unless PYTEST_RUNNING is set (only the
# subprocess tests in tests/test_settings_fail_closed.py set it). read_env
# only fills variables that are not set yet, so precedence is: process env,
# then settings_test.py's defaults (tests only), then .env.
env_file = BASE_DIR / '.env'
if env_file.exists() and not os.environ.get('PYTEST_RUNNING'):
    environ.Env.read_env(str(env_file))

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = env('DEBUG')

# SECURITY WARNING: keep the secret key used in production secret!
# YER-240: refuse to start without a SECRET_KEY. A weak one (short, a
# placeholder, or 'django-insecure-...') is refused too, unless DEBUG=True
# was set explicitly for local development, where it only warns.
# Read raw from os.environ (read_env above has loaded .env into it): env()
# would treat a key starting with '$' as a reference to another variable.
SECRET_KEY = os.environ.get('SECRET_KEY', '').strip()
_secret_key_problem = secret_key_problem(SECRET_KEY)
if _secret_key_problem:
    _hint = (
        'Generate one with: python -c "from django.core.management.utils '
        'import get_random_secret_key; print(get_random_secret_key())"'
    )
    if not SECRET_KEY or not DEBUG:
        raise ImproperlyConfigured(f'{_secret_key_problem}. {_hint}')
    warnings.warn(
        f'{_secret_key_problem}; allowed only because DEBUG=True. {_hint}',
        RuntimeWarning,
        stacklevel=1,
    )
    del _hint
del _secret_key_problem

# Base allowed hosts (can be extended by NGROK_URL)
ALLOWED_HOSTS_BASE = env.list('ALLOWED_HOSTS', default=['localhost', '127.0.0.1', '[::1]'])

# CSRF Configuration for webhooks
# Required for Django 4.0+ when using HTTPS webhooks in production
# In production, set this to your domain (e.g., https://yourdomain.com)
# For development (localhost), leave empty - not needed
CSRF_TRUSTED_ORIGINS = env.list('CSRF_TRUSTED_ORIGINS', default=[])

# HTTPS enforcement and session security in production.
# These settings are critical for protecting against MITM, session hijacking,
# and cross-site attacks.  Only applied when DEBUG=False.
if not DEBUG:
    # Redirect all HTTP requests to HTTPS (prevents accidental plaintext traffic).
    SECURE_SSL_REDIRECT = True
    # Trust the X-Forwarded-Proto header from the reverse proxy (nginx/Caddy)
    # to detect HTTPS.  Required when SSL terminates at the proxy, not Django.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    # Only send session cookie over HTTPS (prevents session theft via HTTP).
    SESSION_COOKIE_SECURE = True
    # Only send CSRF cookie over HTTPS (prevents CSRF token theft via HTTP).
    CSRF_COOKIE_SECURE = True
    # HTTP Strict Transport Security: browsers remember to use HTTPS for 1 year,
    # preventing SSL-stripping attacks on subsequent visits.
    SECURE_HSTS_SECONDS = 31536000  # 1 year
    # Apply HSTS to all subdomains (prevents subdomain-based downgrade attacks).
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # Allow browsers to preload this site's HSTS policy (hstspreload.org).
    SECURE_HSTS_PRELOAD = True

    # Session cookie hardening: timeout, no JS access, SameSite
    SESSION_COOKIE_AGE = 1209600  # 2 weeks
    # Prevent JavaScript from reading the session cookie (mitigates XSS-based
    # session theft).
    SESSION_COOKIE_HTTPONLY = True
    # SameSite=Lax: cookie is sent on top-level navigations but not on
    # cross-site sub-requests, preventing most CSRF attacks.
    SESSION_COOKIE_SAMESITE = "Lax"

    # CSRF cookie SameSite. HttpOnly is omitted because Inertia requests read the
    # csrftoken cookie; see .claude/rules/web.md.
    CSRF_COOKIE_SAMESITE = "Lax"


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'src.core',  # Core models for habit reward system
    'django_vite',  # Vite asset integration
    'inertia',  # Inertia.js server adapter
]

# Custom User Model
# Must be set before any migrations are created
AUTH_USER_MODEL = 'core.User'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'src.web.middleware.ContentSecurityPolicyMiddleware',  # CSP headers
    'whitenoise.middleware.WhiteNoiseMiddleware',  # Serve static files
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'src.web.middleware.WebAuthMiddleware',  # Web login redirect
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'src.web.middleware.InertiaFlashMiddleware',  # Django messages → Inertia flash props
    'inertia.middleware.InertiaMiddleware',  # Inertia.js protocol
]

ROOT_URLCONF = 'src.habit_reward_project.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'src' / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'src.web.context_processors.csp_nonce',
            ],
        },
    },
]

WSGI_APPLICATION = 'src.habit_reward_project.wsgi.application'
ASGI_APPLICATION = 'src.habit_reward_project.asgi.application'


# Database
# https://docs.djangoproject.com/en/5.0/ref/settings/#databases

DATABASES = {
    'default': env.db('DATABASE_URL', default=f'sqlite:///{BASE_DIR}/db.sqlite3')
}

# Reuse database connections for 10 minutes instead of closing after each
# request. This reduces connection overhead in ThreadPoolExecutor workers
# for PostgreSQL/MySQL.
# NOTE: SQLite ignores CONN_MAX_AGE (no connection pooling benefit).
# NOTE: Tune based on thread pool size - with 10 workers, you need at least
# 10 DB connections available on PostgreSQL/MySQL.
DATABASES['default']['CONN_MAX_AGE'] = env.int('CONN_MAX_AGE', default=600)


# Password validation
# https://docs.djangoproject.com/en/5.0/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.0/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.0/howto/static-files/

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'frontend' / 'dist', BASE_DIR / 'frontend' / 'public']

# WhiteNoise configuration for serving static files
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}

# Default primary key field type
# https://docs.djangoproject.com/en/5.0/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# =============================================================================
# CUSTOM SETTINGS FOR HABIT REWARD BOT
# =============================================================================

# Telegram Bot Configuration
TELEGRAM_BOT_TOKEN = env('TELEGRAM_BOT_TOKEN', default='test_token')

# Webhook URL: Use NGROK_URL if set (for development), otherwise use explicit TELEGRAM_WEBHOOK_URL
NGROK_URL = env('NGROK_URL', default=None)
if NGROK_URL and NGROK_URL.strip():
    # Derive webhook URL from ngrok URL
    TELEGRAM_WEBHOOK_URL = f"{NGROK_URL.rstrip('/')}/webhook/telegram"
    # Extract domain and add to ALLOWED_HOSTS
    import re
    ngrok_domain = re.sub(r'https?://', '', NGROK_URL).split('/')[0]
    # Combine base hosts with ngrok domain
    ALLOWED_HOSTS = list(ALLOWED_HOSTS_BASE)
    if ngrok_domain not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(ngrok_domain)
else:
    # Use explicit webhook URL if NGROK_URL is not set
    TELEGRAM_WEBHOOK_URL = env('TELEGRAM_WEBHOOK_URL', default=None)
    ALLOWED_HOSTS = ALLOWED_HOSTS_BASE

# Optional: Default User Configuration
DEFAULT_USER_TELEGRAM_ID = env('DEFAULT_USER_TELEGRAM_ID', default=None)

# Gamification Configuration
_streak_multiplier_warned = False
if env('STREAK_MULTIPLIER_RATE', default=None) and not _streak_multiplier_warned:
    warnings.warn(
        "STREAK_MULTIPLIER_RATE is deprecated and no longer used. "
        "The reward chance now depends only on the streak (feature 0048).",
        DeprecationWarning,
        stacklevel=1,
    )
    _streak_multiplier_warned = True
for _removed in ('STREAK_REDUCTION_RATE', 'MIN_NO_REWARD_PROBABILITY'):
    if env(_removed, default=None):
        warnings.warn(
            f"{_removed} is deprecated and no longer used (feature 0048): "
            "the reward chance now depends only on the streak.",
            DeprecationWarning,
            stacklevel=1,
        )
# Reward chance (feature 0048): p(s) = BASE + BONUS * (1 - exp(-(s-1)/TAU)), capped at CAP.
# Plain constants on purpose (not env-tunable).
REWARD_CHANCE_BASE = 20.0
REWARD_CHANCE_STREAK_BONUS = 30.0
REWARD_CHANCE_STREAK_TAU = 5.5
REWARD_CHANCE_CAP = 50.0
# Streak freeze (feature 0048): rolled only when a completion wins no prize.
FREEZE_DROP_CHANCE = 10.0          # percent
MAX_FREEZES_PER_HABIT = 1          # also enforced by habit_freeze_count_range
FREEZE_JOB_INTERVAL_SECONDS = 900  # periodic burn job (bot JobQueue)
# "Marked through the API" messages (issue #187). Telegram allows deletion for 48 hours.
API_NOTICE_LIFETIME_HOURS = 24
MESSAGE_DELETION_INTERVAL_SECONDS = 900
PROGRESS_BAR_LENGTH = env.int('PROGRESS_BAR_LENGTH', default=10)
RECENT_LOGS_LIMIT = env.int('RECENT_LOGS_LIMIT', default=10)
NO_REWARD_PROBABILITY_PERCENT = env.float('NO_REWARD_PROBABILITY_PERCENT', default=50.0)

# Logging Configuration
LOG_LEVEL = env('LOG_LEVEL', default='INFO')
LOG_FORMAT = env('LOG_FORMAT', default='%(asctime)s - %(name)s - %(levelname)s - %(message)s')

# Internationalization Configuration
SUPPORTED_LANGUAGES = env.list('SUPPORTED_LANGUAGES', default=['en', 'ru', 'kk'])
DEFAULT_LANGUAGE = env('DEFAULT_LANGUAGE', default='en')

# Predefined habit categories with emojis
HABIT_CATEGORIES = [
    ("health", "🏃 Health"),
    ("productivity", "💼 Productivity"),
    ("social", "👥 Social"),
    ("learning", "📚 Learning"),
    ("fitness", "💪 Fitness"),
    ("mindfulness", "🧘 Mindfulness")
]

# Habit validation limits
HABIT_NAME_MAX_LENGTH = 100
HABIT_WEIGHT_MIN = 0
HABIT_WEIGHT_MAX = 30

# Web auth rate limit (django-ratelimit format, e.g. '10/m', '5/m')
AUTH_RATE_LIMIT = env('AUTH_RATE_LIMIT', default='10/m')
# Status polling rate limit (higher than auth because polling is frequent)
AUTH_STATUS_RATE_LIMIT = env('AUTH_STATUS_RATE_LIMIT', default='30/m')
# Dashboard actions (complete/revert habit) rate limit per user
DASHBOARD_ACTION_RATE_LIMIT = env('DASHBOARD_ACTION_RATE_LIMIT', default='60/m')

# Thread pool size for background login processing (DB writes + Telegram send).
# Default 10: balances concurrency with SQLite's file-level write lock.
# Each worker blocks for a Telegram API round-trip (~200ms-2s).  10 workers
# can handle ~5-50 concurrent logins depending on API latency.
# For PostgreSQL: can increase to 50-100.
# For SQLite: keep at 10 max due to write lock contention.
# Monitor 503 errors to detect if this needs tuning.
WEB_LOGIN_THREAD_POOL_SIZE = env.int('WEB_LOGIN_THREAD_POOL_SIZE', default=10)

# Login request expiry in minutes (how long users have to confirm in Telegram).
# Must stay in sync with frontend LOGIN_EXPIRY_MS in Login.vue.
WEB_LOGIN_EXPIRY_MINUTES = env.int('WEB_LOGIN_EXPIRY_MINUTES', default=5)

# Number of consecutive cache write failures before the CacheManager raises
# CacheWriteError (circuit breaker).  High enough to tolerate transient blips
# (e.g. Redis failover ~1-5s), low enough to surface genuine misconfiguration.
# See src/web/services/web_login_service/cache_operations.py.
CACHE_FAILURE_THRESHOLD = env.int('CACHE_FAILURE_THRESHOLD', default=5)

# WebSocket rate limits (src/realtime/websocket.py): connection attempts per IP
# and messages per user, each within a window in seconds. Zero would lock everyone
# out (limit) or switch the limiter off (window), so startup fails instead.
def _positive_int(name: str, default: int) -> int:
    value = env.int(name, default=default)
    if value < 1:
        raise ImproperlyConfigured(f'{name} must be a positive integer, got {value}.')
    return value


WEBSOCKET_CONNECTION_RATE_LIMIT = _positive_int('WEBSOCKET_CONNECTION_RATE_LIMIT', default=10)
WEBSOCKET_CONNECTION_RATE_WINDOW = _positive_int('WEBSOCKET_CONNECTION_RATE_WINDOW', default=60)
WEBSOCKET_MESSAGE_RATE_LIMIT = _positive_int('WEBSOCKET_MESSAGE_RATE_LIMIT', default=10)
WEBSOCKET_MESSAGE_RATE_WINDOW = _positive_int('WEBSOCKET_MESSAGE_RATE_WINDOW', default=60)

# Shared cache backend. Web login sets wl_pending:* in the API process; the bot
# process clears it on Confirm/Deny. LocMemCache is per-process, so local dev
# with separate `make api` + `make bot` would poll "pending" forever after confirm.
# Atomic counters keep parallel requests within the rate limits.
# In Docker, /app/data is writable by botuser (SQLite volume); project root is not.
_cache_parent = BASE_DIR / 'data' if (BASE_DIR / 'data').is_dir() else BASE_DIR
_DJANGO_CACHE_DIR = _cache_parent / '.django_cache'
_DJANGO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
CACHES = {
    'default': {
        'BACKEND': 'src.utils.atomic_file_cache.AtomicFileBasedCache',
        'LOCATION': str(_DJANGO_CACHE_DIR),
        # At the limit Django deletes a random third of the files, live rate-limit
        # counters and pending logins included. The default of 300 is easy to reach.
        'OPTIONS': {'MAX_ENTRIES': 5000},
    }
}


# =============================================================================
# INERTIA.JS + VITE CONFIGURATION
# =============================================================================

INERTIA_LAYOUT = 'base.html'

DJANGO_VITE = {
    'default': {
        'dev_mode': DEBUG,
        'dev_server_host': env('DJANGO_VITE_DEV_SERVER_HOST', default='localhost'),
        'dev_server_port': env.int('DJANGO_VITE_DEV_SERVER_PORT', default=5173),
    }
}


# =============================================================================
# LOGGING CONFIGURATION
# =============================================================================

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {name} {message}',
            'style': '{',
        },
        'simple': {
            'format': '{levelname} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': LOG_LEVEL,
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'src': {
            'handlers': ['console'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
        # At INFO httpx logs every request URL, and Telegram API URLs contain
        # the bot token.
        'httpx': {
            'level': 'WARNING',
        },
    },
}
