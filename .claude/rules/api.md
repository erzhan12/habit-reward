---
paths:
  - "src/api/**"
  - "asgi.py"
  - "src/core/management/commands/start_web.py"
  - "tests/api/**"
  - "scripts/test_api.sh"
---

# REST API Rules (Feature 0022)

## Architecture

FastAPI alongside Django: `Mobile/Web Client → FastAPI (src/api/) → Service Layer → Django ORM → DB`. Combined ASGI entry point in `asgi.py`.

**Structure**: `src/api/main.py` (factory), `config.py` (JWT/CORS), `dependencies/auth.py` (JWT), `exceptions.py`, `v1/routers/` (endpoints).

## Running

```bash
uvicorn asgi:app --reload --port 8000
# Docs: /docs (Swagger), /redoc
```

## JWT Authentication

`POST /v1/auth/request-code` sends a code to Telegram; `POST /v1/auth/verify-code` returns `access_token` (15min) + `refresh_token` (7d). `POST /v1/auth/login` is disabled (410). Use `Authorization: Bearer <token>`. Refresh with `POST /v1/auth/refresh`. Logout doesn't blacklist tokens (TODO: Redis).

**Dependency**: `current_user: Annotated[User, Depends(get_current_active_user)]` (JWT only). Some habits and users endpoints use `get_current_user_flexible`, which also accepts an API key in `X-API-Key`.

## Endpoints

- **Auth** `/v1/auth`: request-code, verify-code, refresh, logout
- **Users** `/v1/users`: me, update, settings
- **Habits** `/v1/habits`: CRUD, complete, batch-complete
- **Habit Logs** `/v1/habit-logs`: list, get, revert (DELETE)
- **Rewards** `/v1/rewards`: CRUD, progress, claim, toggle-active
- **Streaks** `/v1/streaks`: list, detail
- **Analytics** `/v1/analytics`: completion-rates, rankings, trends
- **Health**: `/health` (NOT `/v1/health`)

## Error Responses

Standardized: `{"error": {"code": "ERROR_CODE", "message": "...", "details": {}}}`. Custom exceptions: `UnauthorizedException` (401), `ForbiddenException` (403), `NotFoundException` (404), `ConflictException` (409), `GoneException` (410), `ValidationException` (422), `TooManyRequestsException` (429), `ServiceUnavailableException` (503, the database stayed busy).

## Configuration (.env)

`API_SECRET_KEY`, `API_ACCESS_TOKEN_EXPIRE_MINUTES=15`, `API_REFRESH_TOKEN_EXPIRE_DAYS=7`, `API_ALGORITHM=HS256`, `API_CORS_ORIGINS`.

The API fails closed, like the Django settings (issue #200): `APISettings.check_startup()` runs in `create_app()` and at the start of `start_web`, before migrations. With `DEBUG` off it refuses a missing or weak `API_SECRET_KEY` and any CORS entry that is not exactly `https://host[:port]` (so no `*`). `API_CORS_ORIGINS` is empty by default, and CORS credentials are off because the API never reads cookies. Do not move this check into Django settings: `collectstatic` in the image build and the bot process run without the key.

## API Test Script

`scripts/test_api.sh`: 70+ assertions, multi-user isolation, error scenarios. Run with `./scripts/test_api.sh`.
