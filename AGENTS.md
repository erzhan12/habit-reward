# AGENTS.md

Habit tracking app with reward gamification. Current stack: Django backend, Vue 3 frontend (Inertia.js), Telegram bot, FastAPI REST API, and WebSocket real-time updates.

Read `tasks/lessons.md` at session start. Development invariants live in `.claude/rules/` (`code-style.md`, `project.md`, `workflows.md`); [RULES.md](RULES.md) is the index. When this file and the current code disagree, follow the code.

## Repository Guidelines

## Project Structure & Module Organization
Source lives in `src/`, split by responsibility: `bot/` holds Telegram handlers, `services/` contains framework-neutral logic, `airtable/` wraps external persistence, `dashboard/` powers Streamlit views, and `habit_reward_project/` mirrors the in-progress Django stack. Shared helpers sit in `src/utils/` plus `src/config.py`. Unit tests mirror this tree inside `tests/`, operational docs stay under `docs/`, while CLI helpers live in `commands/` and `scripts/`. Persisted data or generated assets belong in `staticfiles/` and `deployment/` holds docker-compose manifests plus automation scripts.

## Build, Test, and Development Commands
Run `make sync` once per environment to install dependencies through `uv`. `make bot` executes `uv run python -m src.bot.main` for interactive development, and `make dashboard` starts the Streamlit UI. Use `make lint`, `make format`, and `make check` to run Ruff in lint-only, format, or full validation modes. Quick smoke scripts `./run_bot.sh` and `./run_dashboard.sh` mirror the Make targets when you need minimal bootstrapping.

## Coding Style & Naming Conventions
Target Python 3.13 with PEP 8 spacing (4 spaces, 100-char soft wrap). Favor descriptive snake_case for modules, functions, and variables; constants stay upper snake case. All user-facing strings originate from `src/bot/messages.py`, and bot handlers must follow the validation flow documented in `RULES.md`. Keep side effects isolated to `src/bot/`, leaving `src/services/` portable. Apply type hints on new or modified code paths.

## Testing Guidelines
Pytest with `pytest-asyncio` drives the suite. Co-locate tests with their subject module using the `tests/<package>/test_<feature>.py` naming pattern. Run `uv run pytest tests/` locally before opening a PR, and prefer `uv run pytest --cov=src tests/` to satisfy existing coverage gates. Mock Airtable or Telegram dependencies via fixtures instead of hitting live services.

## Commit & Pull Request Guidelines
Commits use imperative Conventional Commit subjects (`fix: handle reward rollover`). Keep messages under ~72 characters and describe the why in the body when needed. PRs should outline business context, enumerate validation steps (e.g., `make check`, `uv run pytest --cov=src tests/`), link related issues or docs, and attach screenshots or bot transcript snippets for UI or conversational updates.

## Security & Configuration Tips
Never commit secrets; start from `.env.example` and store live credentials only in `.env` or CI secrets. Review `src/config.py` before adding new environment flags, and keep TELEGRAM tokens, API keys, and database URLs in GitHub Actions or server secret stores. When touching auth or messaging flows, cross-check `RULES.md` to preserve locale coverage and validation gating.

## Linear (team YER)

- Before starting work, find the matching Linear issue (Linear MCP); if none exists for non-trivial work, create one in this repository's Linear project.
- Branch name = the issue's `gitBranchName` (contains `yer-NNN`), or put `YER-NNN` in the branch name; put `YER-NNN` in the PR title. PR body: `Fixes YER-NNN` when the PR finishes it, `Refs YER-NNN` when partial.
- Review findings deferred instead of fixed (P2/P3, "only in the list", follow-ups): create a Linear issue in the same project (Backlog, short problem + where in code + link to the PR comment) and name its key in the report.
