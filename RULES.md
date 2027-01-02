# Project Rules — Index

The project rules live in `.claude/rules/`. Claude Code loads the files marked "Always" in every session and the others when it reads a matching file (the table names the main paths; the full lists are in each file's `paths:` front matter).

**Other tools and reviewers:** read the files in `.claude/rules/` directly; this index is only a map.

**Older docs:** plans and reviews in `docs/` may cite sections of this file; those rules are now in `.claude/rules/`.

**Updating rules:** edit the file for the area, not this one. When you add, rename or remove a rule file, update this index and the "Rules" table in `AGENTS.md`.

| Rule file | Main paths | Contents |
|---|---|---|
| `.claude/rules/code-style.md` | Always | Workflow, safety rules, self-improvement loop |
| `.claude/rules/project.md` | Always | Architecture decisions, environment variables |
| `.claude/rules/workflows.md` | Always | Run, lint, test and frontend commands |
| `.claude/rules/bot.md` | `src/bot/**` | User validation, messages and i18n, ConversationHandler, logging, audit log, JobQueue and error handler, habit flows |
| `.claude/rules/backend.md` | `src/core/**`, `src/services/**`, `src/models/**`, `src/utils/**`, `src/dashboard/**`, `scripts/*.py` | Django setup in entry points, repositories, `maybe_await`, transactions, log ordering, Django admin |
| `.claude/rules/streaks.md` | `streak_service.py`, `freeze_service.py`, `habit_service.py`, models, repositories, admin, and the habit handlers, views and API routers | Streak service and cache, grace and exempt days, streak epoch, streak freeze, backdating |
| `.claude/rules/rewards.md` | `reward_service.py`, `habit_service.py`, models, repositories, admin, and the reward handlers, views and API routers | Reward states, recurring and one-time rewards, daily limits, `times_claimed`, chance formula |
| `.claude/rules/api.md` | `src/api/**`, `asgi.py` | Endpoints, JWT, errors, API settings and startup check |
| `.claude/rules/web.md` | `src/web/**`, `src/templates/**`, `Login.vue` | CSP, rate limits, login flow, IP binding, CSRF, web test pitfalls |
| `.claude/rules/frontend.md` | `frontend/**` | Habit card, layouts, live regions, CSS pitfalls |
| `.claude/rules/themes.md` | `frontend/src/**`, `src/web/views/theme.py` | Theme config, adding a theme, colour tokens, reward celebration, pitfalls |
| `.claude/rules/realtime.md` | `src/realtime/**`, `useRealtimeSync.js` | Auth, limits, close codes, notification scheduling, tests |
| `.claude/rules/deployment.md` | `deployment/**`, `.github/workflows/**`, `scripts/**`, `src/habit_reward_project/**` | Shared Caddy, deploy gate, adding a production variable, fail-closed settings |
| `.claude/rules/testing.md` | `tests/**`, `frontend/tests/**` | Mocking, assertions, DB-backed tests |
