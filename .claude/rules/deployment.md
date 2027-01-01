---
paths:
  - "deployment/**"
  - ".github/workflows/**"
  - "scripts/**"
  - "src/habit_reward_project/**"
  - ".env*.example"
  - "tests/scripts/**"
---

# Deployment and Production Settings Rules

## Caddy Deployment

**Architecture**: 2 containers — Web (Django+Bot+SQLite) + Caddy (auto HTTPS).

**Files**: `deployment/caddy/Caddyfile`, `deployment/docker/docker-compose.yml`, `.github/workflows/deploy-caddy.yml`.

**Deploy test gate (YER-250)**: the `test` job in `deploy-caddy.yml` calls `.github/workflows/ci.yml`, so deploy runs the same ruff, pytest, vitest, frontend build and Caddyfile checks as a pull request. The YER-203 SSH host-key pin check is a separate `ssh-pin` job; `build` waits for both. Check names appear as `Run Tests / <job name>`.

**Shared Caddy**: `habit_reward_caddy` fronts every `*.habitreward.org` site (lexi, dayforge, progrevstories, …). Deploys must never stop it.
- Never run `docker-compose down` in a deploy.
- Update with `up -d --no-deps --pull never web`: it recreates only `web`. The deploy starts Caddy only when it is missing or stopped.
- Apply Caddyfile edits with `docker exec habit_reward_caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile`. Retry it, because a just-recreated Caddy may not have its admin API up yet.
- Mount the `caddy/` directory, not the single file. A single-file bind mount pins the old inode after the deploy re-extracts the Caddyfile, so reload would re-read stale config.
- Change the Caddyfile only through this repository. The deploy re-extracts the committed file, so an edit made on the server is lost on the next deploy.
- `habitreward.org` and `lexi.habitreward.org` cap request bodies (413 above the limit) and hold requests for up to 30s while their app restarts (`lb_try_duration`). A slower restart still answers 502. Do not add `health_uri` to them: Caddy would keep answering 503 until the next probe after the app is back. Keep the lexi block in sync with `deployment/caddy/lexi.caddy` in the lexi repo.
- The `dayforge.habitreward.org` block must keep `handle /mcp*` → `host.docker.internal:8009` next to its catch-all `handle`. Day Forge's `deployment/caddy/dayforge.caddy` is the reference for that routing.
- The `Check Day Forge MCP route` step in `deploy-caddy.yml` fails the deploy when `/mcp/health` returns 404. Other failures only warn, because they belong to the Day Forge container.

**Cloudflare ranges**: `habitreward.org` is proxied by Cloudflare, and the Caddyfile lists its addresses. `check-cloudflare-ranges.yml` compares them with the published list every week and fails on a difference.

**DB**: `/home/deploy/habit_reward_bot/data/db.sqlite3`. Backup: `cp data/db.sqlite3 backups/db_$(date +%Y%m%d).sqlite3`.

**Domain blocking**: Caddy catch-all (MUST come last) rejects non-configured domains with 444.

**Health checks**: `start_period=60s`, `--max-time 5` in curl. Keep Dockerfile and compose consistent.

## Production settings

A new production variable must be added in three places: the `.env` step of `deploy-caddy.yml`, `KEYS` in `scripts/write_env_file.py`, and `docker-compose.yml`. `tests/scripts/test_write_env_file.py` fails if one is missed.

Django settings fail closed (YER-240): `DEBUG` defaults to `False`, and `SECRET_KEY` is required. A weak key (under 50 chars, under 5 unique chars, `django-insecure-...`, or a placeholder) is refused at startup and by `scripts/write_env_file.py`; it only warns when `DEBUG=True` is set explicitly. Rules: `src/habit_reward_project/secret_key.py`. Tests get both from `settings_test.py`.
