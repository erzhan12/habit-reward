# AGENTS.md

Habit tracking app with reward gamification. Current stack: Django backend, Vue 3 frontend (Inertia.js), Telegram bot, FastAPI REST API, and WebSocket real-time updates.

Read `tasks/lessons.md` at session start. The project rules live in `.claude/rules/`, split by area; see [Rules](#rules) for which file to read. When this file and the current code disagree, follow the code.

## Rules

Claude Code loads the files in `.claude/rules/` by path. Other tools do not, so read the file for the area you change; an area may need more than one file. The table names the main paths; the full list is in each file's `paths:` front matter. [RULES.md](RULES.md) is the index with the contents of each file.

| Area | Rule file |
|---|---|
| Every change | `.claude/rules/code-style.md`, `.claude/rules/project.md`, `.claude/rules/workflows.md` |
| Telegram bot: `src/bot/**` | `.claude/rules/bot.md` |
| Repositories, services, admin: `src/core/**`, `src/services/**`, `src/models/**`, `src/utils/**`, `src/dashboard/**`, `scripts/*.py` | `.claude/rules/backend.md` |
| Streaks, freezes, backdating: `streak_service.py`, `freeze_service.py`, `habit_service.py`, models, repositories, admin, and the habit handlers, views and API routers | `.claude/rules/streaks.md` |
| Rewards: `reward_service.py`, `habit_service.py`, models, repositories, admin, and the reward handlers, views and API routers | `.claude/rules/rewards.md` |
| REST API: `src/api/**`, `asgi.py` | `.claude/rules/api.md` |
| Web views, login, security: `src/web/**`, `src/templates/**`, `Login.vue` | `.claude/rules/web.md` |
| Frontend: `frontend/**` | `.claude/rules/frontend.md` |
| Themes: `frontend/src/**`, `src/web/views/theme.py` | `.claude/rules/themes.md` |
| WebSocket updates: `src/realtime/**`, `useRealtimeSync.js` | `.claude/rules/realtime.md` |
| Deployment, production settings: `deployment/**`, `.github/workflows/**`, `scripts/**`, `src/habit_reward_project/**` | `.claude/rules/deployment.md` |
| Tests: `tests/**`, `frontend/tests/**` | `.claude/rules/testing.md` |

## Repository Guidelines

## Project Structure & Module Organization
Source lives in `src/`, split by responsibility: `core/` holds the Django models, repositories and admin, `services/` the business logic, `bot/` the Telegram handlers, `api/` the FastAPI REST API, `web/` the Inertia views, `realtime/` the WebSocket endpoint, `habit_reward_project/` the Django settings, and `dashboard/` a Streamlit dashboard. The Vue app lives in `frontend/`. Shared helpers sit in `src/utils/` plus `src/config.py`. Unit tests live in `tests/`, operational docs under `docs/`, CLI helpers in `scripts/`, and reusable prompt templates in `commands/`. `staticfiles/` is generated; `deployment/` holds the docker-compose manifests, the Caddy config and automation scripts.

## Build, Test, and Development Commands
Run `make sync` once per environment to install dependencies through `uv`. `make api` serves Django and FastAPI together, `make frontend` starts the Vite dev server, `make bot` executes `uv run python -m src.bot.main` for interactive development, and `make dashboard` starts the Streamlit UI. `make lint` runs the Ruff check that CI runs, `make format` reformats the code, and `make check` only prints the lint fixes Ruff would make. Quick smoke scripts `./run_bot.sh` and `./run_dashboard.sh` mirror the Make targets when you need minimal bootstrapping.

## Coding Style & Naming Conventions
Target Python 3.13 with PEP 8 spacing (4 spaces, 100-char soft wrap). Favor descriptive snake_case for modules, functions, and variables; constants stay upper snake case. All user-facing strings originate from `src/bot/messages.py`, and bot handlers must follow the validation flow documented in `.claude/rules/bot.md`. Keep side effects isolated to `src/bot/`, leaving `src/services/` portable. Apply type hints on new or modified code paths.

## Testing Guidelines
Pytest with `pytest-asyncio` drives the suite. Put tests for a `src/` package in `tests/<package>/test_<feature>.py`; tests that cross packages may sit flat in `tests/`. Run `uv run pytest tests/` locally before opening a PR; `uv run pytest --cov=src tests/` adds a coverage report. Mock Telegram dependencies via fixtures instead of hitting live services.

## Commit & Pull Request Guidelines
Commits use imperative Conventional Commit subjects (`fix: handle reward rollover`). Keep messages under ~72 characters and describe the why in the body when needed. PRs should outline business context, enumerate validation steps (e.g., `make lint`, `uv run pytest tests/`), link related issues or docs, and attach screenshots or bot transcript snippets for UI or conversational updates.

## Security & Configuration Tips
Never commit secrets; start from `.env.example` and store live credentials only in `.env` or CI secrets. Review `src/config.py` before adding new environment flags, and keep TELEGRAM tokens, API keys, and database URLs in GitHub Actions or server secret stores. When touching auth or messaging flows, cross-check `.claude/rules/web.md` and `.claude/rules/bot.md` to preserve locale coverage and validation gating.

## Task tracking (GitHub Issues + Trello)
- **Technical tasks, bugs, security findings, cleanup, review findings, deferred P2/P3, and PR-linked work** go to **GitHub Issues** in this repository. Before starting non-trivial work, find the matching GitHub issue (or create one if none exists).
- Every GitHub Issue (bugs, tech debt, deferred P2/P3, review findings, nightly-queue findings) gets its own card on the Trello board **Projects** (`https://trello.com/b/PKAlh7cS/projects`). The card has 1–3 lines and a link to the Issue, with labels for the repo (`habit-reward`) and priority (P0–P3). Trello cards and GitHub Issues match one-to-one; details live only in the Issue. Large features and ideas also live on this board.
- **Branch naming & PR linking:** Use category prefixes `feature/`, `fix/`, `docs/`, or `chores/` (plural `chores/`, not `chore/`), including the GitHub issue number where applicable (e.g., `fix/123-short-slug`, `feature/45-short-slug`, `chores/78-cleanup`). Reference the issue in the PR body with `Fixes #N` when the PR completes it or `Refs #N` when partial.
- **Legacy task ids in PRs:** If the work comes from an older Linear task or a Trello card, also put its `YER-NNN` in the PR body next to `Fixes #N` / `Refs #N`, so the GitHub/Trello/Linear sync can link the PR to that issue and card.
- **Deferred review findings** (P2/P3, follow-ups): create a GitHub issue in this repository (short problem + where in code + link to the PR comment) and include its `#N` in the report. Each Issue gets its own Trello card on **Projects**: 1–3 lines + a link to the Issue, with labels for `habit-reward` and P0–P3. Trello cards and Issues match one-to-one; details live only in the Issue.
