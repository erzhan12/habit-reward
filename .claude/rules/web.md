---
paths:
  - "src/web/**"
  - "src/templates/**"
  - "frontend/src/pages/Login.vue"
  - "frontend/src/main.js"
  - "tests/web/**"
---

# Web Views, Login and Security Rules

## Web Interface Security Patterns (Feature 0036)

### Security Headers

`ContentSecurityPolicyMiddleware` (`src/web/middleware.py`) sets CSP (`style-src-elem` is strict with a nonce; `style-src-attr` still allows inline styles for Vue `:style`), X-Content-Type-Options, X-Frame-Options, Referrer-Policy in production (`DEBUG=False`). CSP nonce via `request.csp_nonce` → `csp_nonce` context processor → `<meta name="csp-nonce">`.

### Authentication Endpoint Hardening

**Rate limiting**: All auth endpoints use `django-ratelimit`. Rate configurable via `settings.AUTH_RATE_LIMIT` (default `'10/m'`); status polling uses `settings.AUTH_STATUS_RATE_LIMIT` (default `'30/m'`). Always pair `method=` with `@require_POST`/`@require_GET`. Dashboard actions: `settings.DASHBOARD_ACTION_RATE_LIMIT` (default `'60/m'`), shared `group="dashboard_action"`.

**Anti-enumeration**: Bot-login endpoint MUST NOT leak username existence. Both paths return identical `{token, expires_at}` + 200. Background work (DB write + Telegram send) runs in `_login_executor` (bounded ThreadPoolExecutor). `check_status()` reads both cache keys in one `cache.get_many()`, falls back to the DB only when both are missing, and adds random jitter on every path (50-200ms by default, `secrets.SystemRandom()`).

**Token replay prevention**: After confirmation, token status transitions `confirmed → used` atomically in `mark_as_used()` (see DB Patterns).

**Token flow**: View receives POST → service looks up user (same path for known/unknown) → `secrets.token_urlsafe(32)` → background job in `_login_executor` (both paths set `wl_pending:{token}` first; known users also get the DB write + Telegram send) → IP binding saved → return `{token, expires_at}` → frontend polls with exponential backoff (2s→30s cap) → bot confirms → next poll returns "confirmed" → `POST /complete/` → session created.

**Frontend polling** (`Login.vue`): Exponential backoff (2s, doubling to 30s, plus 0-1s jitter) via recursive `setTimeout` (NOT `setInterval`). Server's `expires_at` drives client-side expiry (floor 60s, cap 5min). Stops after 5 consecutive network failures.

**IP binding**: Tokens bound to originating IP via `LoginTokenIpBinding`. Both status and complete endpoints enforce IP matching.

**Thread pool**: `ThreadPoolExecutor(max_workers=WEB_LOGIN_THREAD_POOL_SIZE)` with semaphore-based circuit breaker (`_queue_slots`). HTTP 503 when queue full. Named done callback `_release_queue_slot`.

**Background failure**: any exception in the job, temporary or permanent, marks the token failed via the `wl_failed:{token}` cache key, so the client sees "error" instead of polling; there is no retry. Only the log level depends on the error type. Exception: an invalid `telegram_id` leaves the token pending until its TTL, like an unknown user (anti-enumeration). All cache writes wrapped in try/except.

### Repository Pattern in Web Views

Most views are async: `await maybe_await(service_or_repo_call)`. The sync auth views call async code through `call_async` (`src/web/utils/sync.py`), not `run_sync_or_async`, which returns an unawaited coroutine under ASGI. In tests, mock `call_async` to avoid SQLite locking.

### Other Web Patterns

- **Telegram username recycling**: `update_telegram_username` clears from previous owner before assigning. `/start` always syncs username.
- **CSRF**: `Login.vue` reads the token from `<meta name="csrf-token">`; Inertia requests read the `csrftoken` cookie (`frontend/src/main.js`). Do NOT set `CSRF_COOKIE_HTTPONLY=True`: it would break the Inertia requests.
- **Batch queries**: Use batch queries for per-item aggregates. `get_latest_streak_counts()` uses Django `Subquery` for one-query streak fetch.

## Web Login Status: String Returns & Enum Comparisons

- **Return values** from `check_status()`: plain strings for JSON serialization
- **Comparisons** in handlers/queries: `WebLoginRequest.Status.PENDING.value` for type safety

## Web Login Security Patterns

### Token & Validation
- `secrets.token_urlsafe(32)` → 43 chars. Validation: `TOKEN_MIN_LENGTH=40`, `TOKEN_MAX_LENGTH=50`.
- Username regex synced between `src/web/utils/validation.py` and `frontend/src/pages/Login.vue`. The `Check Pattern Sync` workflow verifies this on PRs; `scripts/check_validation_sync.sh` is an optional local hook.
- `CheckConstraint` (`user_telegram_username_format`) enforces format at DB level (bypasses `save()`).

### IP & Proxy
- Client IP: always `REMOTE_ADDR` (`websocket.client` in FastAPI). uvicorn sets it from X-Forwarded-For for the peers in `FORWARDED_ALLOW_IPS` (`docker-compose.yml`). Caddy fills the header from `Cf-Connecting-Ip` for requests from Cloudflare's ranges, otherwise from the peer. Never read these headers in app code: clients can forge them.
- `_anonymize_ip()`: 64-bit SHA-256 prefix for GDPR-safe logging.

### Timing & Caching
- Jitter applied to ALL status paths (including confirmed/denied/used) — named constants `_JITTER_MIN`/`_JITTER_MAX`.
- `_ensure_utc()` for datetime comparisons — Django may return naive datetimes.
- `wl_pending` cache key is the background job's first write, for known and unknown users alike, so the request thread does the same work on both paths — anti-enumeration.
- Cache TTL: `_cache_ttl_seconds(expires_at, min_ttl=1)` — always use this helper.
- `CacheManager.set` threshold check MUST be inside `_lock` to prevent race condition.

### Threading & Testing
- Mock Django cache across threads: patch `LocMemCache` class, not the proxy (thread-local connections).
- SQLite threading tests: use `RequestFactory` not `Client()`, mock `login()` and `call_async`.
- Queue bound: the `_queue_slots` semaphore (`_MAX_QUEUED_LOGINS`, default 50) alone. Do not replace the executor's private `_work_queue`.
- Multi-threaded tests: apply `patch.object(...)` once on the main thread around thread start/join, never inside the worker. Per-thread patches on the same attribute interleave enter/exit and leak the real method to some workers.
- Login executor jobs outlive their test. `tests/web/conftest.py::_drain_login_executor` (autouse) shuts the executor down with `wait=True` and resets `_login_executor` after every web test. A test that runs the real executor outside `tests/web/` needs the same drain: move the fixture to the root `conftest.py`.
- Why it matters: the test DB is a shared-cache `:memory:` SQLite. When a leftover job writes to it during the next test, that test's write fails with `database table is locked`. SQLITE_LOCKED fails immediately and ignores the busy timeout.

### DB Patterns
- `mark_as_used()`: `SELECT FOR UPDATE` inside `transaction.atomic()` for row-level locking (PostgreSQL). SQLite: no-op but sequential via file lock.
- Token collision: retry with `IntegrityError` catch, write pending cache for new token.

### Named Constants
`TOKEN_BYTES=32`, `TOKEN_GENERATION_MAX_RETRIES=3`, `_MIN_FAILED_MARKER_TTL_SECONDS=60`. The cache failure threshold is the `CACHE_FAILURE_THRESHOLD` setting (default 5).

### Other
- SQLite system check: Warning for pool 2-10, Error for >10 (`web.E003`).
- Per-token rate limiting on `bot_login_status`: 10/m using token from URL path.
- `Login.vue` uses server's `expires_at` for client expiry (floor 60s, cap `LOGIN_EXPIRY_MS`).
- HTML escaping: store unescaped in DB. `send_login_notification` sends plain text without `parse_mode`, so user-controlled `device_info` is never parsed as markup; if that changes, escape it there.
- Exception chaining: `validate_iana_timezone` chains with `from e`.
- Keep `SECURITY.md` in sync with login flow changes.

### Web Test File Organization
- `tests/web/conftest.py` — shared fixtures
- `test_auth_*.py` — login flow: request, status, complete, IP binding, helpers, integration
- `test_<page>_views.py` — one file per page (dashboard, history, rewards, analytics, theme)
- `test_middleware.py`, `test_csp_middleware.py`, `test_cache_operations.py`, `test_timing_jitter.py`, `test_cleanup_command.py`, `test_web_login_handler.py`
