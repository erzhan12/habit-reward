# Development Rules & Patterns

## Theme System (Feature 0037: Advanced Theme Engine)

The web UI supports 11 theme personalities with full layout/interaction/animation control, persisted on the User model. Each theme is a distinct experience: different layouts, interaction patterns, animations, fonts, and reward celebrations.

**11 Theme IDs**: `clean_modern` (default), `gamified_arcade`, `cozy_warm`, `minimalist_zen`, `ios_native`, `dark_focus`, `retro_terminal`, `nature_forest`, `night_arcade`, `ticket_stub`, `quest_log`.

**Architecture**:
- `User.theme` (CharField, default `'clean_modern'`) — stored in DB, 11 choices defined in `User.THEME_CHOICES`
- `InertiaFlashMiddleware` in `src/web/middleware.py` shares `userTheme` as a global Inertia prop
- `frontend/src/themes/index.js` — theme configs with extended schema (cssVars, classes, font, interactions, animations, reward, pageLayout) + `DEFAULTS` object + `resolveTheme()` deep-merge + backward-compat aliases for old theme IDs
- `frontend/src/composables/useTheme.js` — reads `page.props.userTheme`, applies CSS vars via View Transitions API (falls back to opacity cross-fade), loads theme fonts async. Exposes `applyTheme(id)` for live preview in Theme.vue.
- `frontend/src/composables/useThemeFont.js` — dynamic Google Fonts loading with in-memory cache, sets `--font-family` CSS var
- `frontend/src/composables/useThemeInteraction.js` — resolves `interactions.habitComplete` to real components: `HabitDoneButton`, `HabitDoneCheckbox`, `HabitDoneToggle`, `HabitDoneSwipe`. Swipe falls back to button on non-touch devices via `matchMedia('(pointer: coarse)')`.
- `frontend/src/composables/useThemeAnimation.js` — card entrance styles, streak fire classes, hover micro-interactions, completion celebrations
- `frontend/src/utils/particles.js` — lightweight canvas-based particle burst (no deps)
- `frontend/src/animations.css` — keyframes for fade/slide/pulse/flicker/bounce + hover utility classes
- `frontend/src/app.css` — `@theme` default variables (clean_modern) + 10 `[data-theme="..."]` override blocks + `--font-family` + body font rule

**Extended config keys per theme**:
- `font`: `{ family, import (Google Fonts URL|null), weight, size }`
- `interactions`: `{ habitComplete: 'button-right'|'checkbox'|'toggle'|'swipe-reveal' }`
- `animations`: `{ cardEntrance, completionCelebration, hoverMicro, streakFire }`
- `reward`: `{ displayMode: 'expand-from-card'|'toast' }`
- `pageLayout`: `{ habitList: 'list'|'grid-2', density: 'spacious'|'normal'|'compact', rewardList }`

**Interaction components** (`frontend/src/components/interactions/`):
- `HabitDoneButton.vue` — standard button with `position` prop (left/right/bottom)
- `HabitDoneCheckbox.vue` — styled checkbox (used by `minimalist_zen`)
- `HabitDoneToggle.vue` — iOS-style toggle switch (used by `ios_native`)
- `HabitDoneSwipe.vue` — swipe-to-reveal with 100px threshold (no theme uses it at the moment)

**HabitCard.vue**: Uses `<component :is>` dynamic slot via `useThemeInteraction`. Swipe mode wraps entire card in `HabitDoneSwipe`. Standard mode places interaction component at configured position. Shared content extracted to `HabitCardContent.vue`.

**Reward celebration** (`frontend/src/components/rewards/`):
- `RewardCelebration.vue` — orchestrator: Teleport to body, toast vs expand-from-card modes, auto-dismiss 3s
- `RewardDefault.vue` — scale-up entrance with progress bar
- `RewardParticles.vue` — scale-up + canvas particle burst
- `RewardQuiet.vue` — simple opacity fade-in
- `RewardToast.vue` — slide-in from right, compact

**Theme picker** (`frontend/src/pages/Theme.vue`):
- Live preview: tapping a theme applies it instantly via `applyTheme()`, debounced save (600ms), reverts on error or page leave
- Mini previews show actual interaction type (button/checkbox/toggle/swipe arrow)
- Personality tags: accent-colored pills showing interaction, layout, density, animation, custom font
- Staggered entrance animations

**Page animations**: Dashboard, Streaks, Rewards, History all use `useThemeAnimation` for card entrance styles, hover micro-interactions, and streak fire classes. Dashboard and Rewards read `pageLayout` for grid/list and density variants.

**Adding a new theme**:
1. Add a choice to `User.THEME_CHOICES` in `src/core/models.py` and run `makemigrations`
2. Add theme definition to `frontend/src/themes/index.js` (any missing extended keys auto-filled by `resolveTheme()` via `DEFAULTS`)
3. Add `[data-theme="..."]` CSS var override block to `frontend/src/app.css`
4. If using external font: CSP already allows `fonts.googleapis.com` and `fonts.gstatic.com`

**Colour tokens** (`--color-*`) are declared in three places that must agree: `app.css` `@theme` (clean_modern defaults), each `[data-theme]` block in `app.css` (pre-hydration paint), and each theme's `cssVars` in `themes/index.js`. `themes.spec.js` enforces this (drift test, whitespace-insensitive) plus a contrast floor: `--color-text-muted` and `--color-text-secondary` reach 4.5:1 on both `--color-bg-card` and `--color-bg-primary` in every theme. `--color-border` (cards, nav, toasts) and `--color-track` (progress-bar tracks) replace hardcoded Tailwind greys — never use `gray-*` / `emerald-*` / `red-*` in components; light themes break.

**Theme class tokens** used by components: `card.{rounded,shadow,border,bg,hoverBg,extra}`, `button.{rounded,padding,primary,secondary}`, `input.base`, `badge.base`, `select.base`.

**Layout variants**: `layout: 'sidebar'` (default) or `'topbar'`.

**Nav styles**: `'default'` | `'frosted'` | `'underline'` | `'glow'`.

**Theme views**: `src/web/views/theme.py` — `theme_page` (GET) and `save_theme` (POST, validates against `VALID_THEMES`).

**Tests**: `tests/web/test_theme_views.py` (backend), `frontend/tests/themes.spec.js` (config validation — all themes have required keys, validation constants, alias resolution).

**Backward compatibility**: Old theme IDs (`dark_emerald`, `light_clean`, etc.) are aliased in `themes/index.js` and migrated in DB migration `0030`. Frontend `getTheme()` resolves aliases transparently.

**VALID_THEMES**: Single source of truth is `User.VALID_THEMES` (derived from `THEME_CHOICES`).

**CSP**: `style-src` includes `https://fonts.googleapis.com`, `font-src` includes `https://fonts.gstatic.com` (set in `ContentSecurityPolicyMiddleware`).

**completionFlash**: Session flash dict in `src/web/views/dashboard.py` includes `reward_name`, `pieces_earned`, `pieces_required` — used by `RewardCelebration` component on habit completion.

**Glass detection**: `isGlass()` in `Theme.vue` checks `theme.classes.card.bg` for `backdrop-blur` — no hard-coded theme IDs.

**Z-index layering**: UndoToast `z-40`, RewardCelebration `z-50`. Celebration always renders above undo toast.

**RewardCelebration positioning**: Uses `marginTop` offset from flex center (not absolute positioning). Card content div has `@click.stop` to prevent backdrop click-dismiss when tapping the card itself.

**RewardCard**: Includes `hoverClass` from `useThemeAnimation()` for theme-specific hover micro-interactions.

**Pitfalls**:
- `applyDomUpdates()` in `useTheme.js` must be synchronous — View Transitions API requires it
- Tailwind dynamic classes (e.g. `space-y-${n}`) don't work with JIT — use explicit static class strings in if/else branches
- Theme picker live preview must revert on `onUnmounted` if the user navigates away without saving
- Theme.vue preview helpers must use `getTheme(id)` (safe fallback) not `themes[id]` (crashes on unknown ID)
- Theme preview borders in `Theme.vue` still use `--color-accent` with a hex opacity suffix (e.g. `+ '30'`); app chrome uses `--color-border`
- `HabitDoneToggle` uses inline style `var(--color-bg-card-hover)` for inactive track — `bg-bg-card-hover` Tailwind class may not be generated (only `hover:bg-bg-card-hover` is scanned)
- `HabitDoneSwipe` has NO `position` prop (unlike Button/Toggle/Checkbox) — it wraps the entire card
- Touch handlers in `HabitDoneSwipe` must guard `e.touches?.length` before accessing `e.touches[0]`
- Inertia does a full page reload on POST redirects (`redirect("/")`) — module-level state, sessionStorage hacks, and `preserveState: true` do NOT survive. Cannot delay UI changes across the reload boundary

## Web UI conventions (feature 0049)

- **Reward chance on the card**: every theme shows it via `OddsChip.vue`; `habitCard.oddsStyle` picks the look (`badge` default, `chip` night_arcade, `stub` ticket_stub, `drop` quest_log; validated by `VALID_ODDS_STYLES`). `showOdds` is gone. The chip toggles an inline hint (curve + copy); it stops touch/pointer propagation so a swipe wrapper is not triggered.
- **Chance data**: the dashboard view sends page-level `chance = {curve: [round(p(1)) … round(p(30))], cap}` and per-habit `nextStreak`; the frontend never duplicates the formula and clamps days past 30 to the last entry. Rounded values: p(7)=40, p(21)=49, 50 from day 24.
- **Card layout**: title row holds only the title; meta row (streak, freeze, odds — chip last so its hint wraps under the row) uses spacing, never "·" (a spec forbids it); outcome has its own line. Completed cards are dimmed by text colour, not whole-card `opacity` (entrance animations with `fill-mode: both` override it).
- **Logout**: one handler in `Layout.vue` (`router.post("/auth/logout/", {}, { onStart, onFinish })`). Inertia's `router.post` returns void and `onError` fires only for validation errors, so there is no "failed" state. Mobile has a top bar with logout (`lg:hidden`); the bottom nav is full at 6 items.
- **Layouts**: `main.js` applies the default `Layout` only when a page leaves `layout` undefined; `layout: null` (Login) renders the bare page.
- **Rewards page order**: the view lifts ACHIEVED rewards to the top (web only). `reward_service.get_user_reward_progress` keeps its own order (ACHIEVED last), pinned by `tests/test_reward_filtering.py` and used by the bot.
- **Live regions** must be on an element that persists (`FlashMessages` container, wrapper around `UndoToast`'s `v-if`). Entrance animations honour `prefers-reduced-motion` in `cardEntranceStyle`; hover micro-interactions are wrapped in `@media (hover: hover)`.

## User Validation Pattern

All Telegram bot command handlers MUST validate user exists and is active before processing.

```python
telegram_id = str(update.effective_user.id)
user = user_repository.get_by_telegram_id(telegram_id)
if not user:
    await update.message.reply_text(msg('ERROR_USER_NOT_FOUND', lang))
    return
if not user.is_active:
    await update.message.reply_text(msg('ERROR_USER_INACTIVE', lang))
    return
```

## Django Initialization for Entry Points

Any entry point that imports from `src.core.repositories` or `src.core.models` MUST configure Django first. Without this: `django.core.exceptions.ImproperlyConfigured`.

```python
"""Entry point script."""
# ruff: noqa: E402
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'src.habit_reward_project.settings')
django.setup()
# Now safe to import Django-dependent modules
```

**Files requiring this**: `src/dashboard/app.py`, `src/bot/main.py`, any standalone script using repositories.

## Message Management & Multi-lingual Support

All user-facing strings MUST use `msg()` from `src/bot/messages.py`. Never hardcode strings. Supported languages: `en`, `ru`, `kk`.

```python
from src.bot.messages import msg
from src.bot.language import get_message_language
lang = get_message_language(telegram_id, update)
await update.message.reply_text(msg('ERROR_USER_NOT_FOUND', lang))
await update.message.reply_text(msg('ERROR_REWARD_NOT_FOUND', lang, reward_name='Coffee'))
```

**Adding new messages**: Add constant to `Messages` class → add translations to `_TRANSLATIONS` → use `msg('KEY', lang)`.

### Telegram Message Formatting

Always use HTML formatting with `parse_mode="HTML"`. Never use Markdown. Escape: `<` → `&lt;`, `>` → `&gt;`, `&` → `&amp;`.

### Date Formatting Standard

User-facing dates: `"%d %b %Y"` → "09 Dec 2025". Concise, international, unambiguous. Exception: streak-freeze strings use `DD.MM` in the bot (`format_short_date` in `src/bot/formatters.py`) and `17 Nov` on the web (`_web_date` in `src/web/views/dashboard.py`, `shortDate` in `frontend/src/components/HabitCardContent.vue`).

## ConversationHandler Pattern Matching

`CallbackQueryHandler` patterns are evaluated in list order — **first match wins**.

**Pitfall** (Feature 0029): If patterns share prefixes, the generic pattern matches before the specific one. E.g., `^claim_reward_` matches `"claim_reward_back"` before `^claim_reward_back$` is reached, causing "Reward progress not found" error.

**Solution**: Order handlers from most specific to least specific:
1. Exact matches (`^exact_string$`) first
2. Specific prefixes before generic prefixes
3. Use `$` anchor for exact matches

```python
# ✅ Specific pattern FIRST, generic SECOND
states={
    AWAITING_REWARD_SELECTION: [
        CallbackQueryHandler(claim_back_callback, pattern="^claim_reward_back$"),
        CallbackQueryHandler(claim_reward_callback, pattern="^claim_reward_"),
    ]
}
```

Always write tests to verify callback routing when patterns share prefixes.

## Logging Pattern

All handlers MUST include info-level logging. Use `logger = logging.getLogger(__name__)`.

**Emoji Legend** (use consistently):
- 📨 Incoming message | 🖱️ Callback/click | ✏️ Text input | 🎯 Selection
- 🎁 Claim reward | 🔄 Status change | 📝 Parameters | 🔍 Query results
- ⚙️ Processing | ✅ Success | 🔥 Streak | ℹ️ Info
- ⚠️ Warning | ❌ Error | 📤 Outgoing response

## Repository Pattern

All DB operations go through repository classes in `src/core/repositories.py`. Never query Django ORM directly from handlers or services.

```python
from src.core.repositories import (
    user_repository, habit_repository, habit_log_repository,
    reward_repository, reward_progress_repository
)
```

### Django ORM Repository Pattern

Repository methods use `sync_to_async` to bridge sync Django ORM with async handlers.

### Why `maybe_await` Is Used Everywhere

`maybe_await` (`src/utils/async_compat.py`) inspects if a value is awaitable and awaits it, or returns directly. This lets service code work across async handlers, sync Django views (`call_async`), and test harnesses. **Do NOT replace** `await maybe_await(repo.method(...))` with `await repo.method(...)` — it breaks sync call sites.

### Performance: Always use `select_related()`/`prefetch_related()` for FK relationships to avoid N+1 queries.

### Django Model Instantiation

Pass dicts to repository `create()`, never instantiate Django models directly in services.

**Auto-set fields** (never pass to create): `auto_now_add` timestamps, `auto_now` updated_at, `date_joined`, fields with defaults.

**Legacy mappings** (historical reference): `'active'` → `'is_active'`, `'created_at'` → `'date_joined'`. System fully migrated from Airtable to Django ORM.

### Computed Values Pattern

Use regular methods, not `@property`, for computed values (async compatibility):
- `get_status()` → RewardStatus | `get_pieces_required()` | `get_progress_percent()` | `get_status_emoji()`

Always `select_related('reward')` when querying RewardProgress.

### Async-Safe ForeignKey Access

Model methods MUST NOT trigger sync DB queries in async contexts (`SynchronousOnlyOperation`).

**Solution**: Cache FK values in repositories after `select_related()`, then model methods use `_cached_*` attributes:

```python
# Repository: cache after select_related
progress._cached_pieces_required = progress.reward.pieces_required

# Model: use cached value
def _get_pieces_required_safe(self):
    if hasattr(self, '_cached_pieces_required'):
        return self._cached_pieces_required
    if hasattr(self, '_state') and 'reward' in self._state.fields_cache:
        return self.reward.pieces_required
    raise ValueError("RewardProgress requires reward to be prefetched or cached")
```

## Service Layer

Business logic in `src/services/`: `habit_service.py`, `streak_service.py`, `reward_service.py`, `audit_log_service.py`. Services coordinate between repositories — no direct DB calls.

### Multi-User Service Pattern

Service methods require `user_id`. Always: get user → pass `user.id` to service methods.

```python
user = await maybe_await(user_repository.get_by_telegram_id(telegram_id))
habits = await maybe_await(habit_service.get_all_active_habits(user.id))
```

### Streak Service Pattern

Three methods + one helper:
1. **`calculate_streak(user_id, habit_id)`** — For LOGGING: returns next streak value
2. **`get_current_streak(user_id, habit_id, user_timezone)`** — For DISPLAYING: validates freshness, returns 0 if broken
3. **`get_validated_streak_map(user_id, habits, user_timezone)`** — Batch display: streak projection of `get_streak_states`
4. **`trailing_streak_state()`** — Pure function behind #2 and #3 (gap engine + freeze prediction, see Streak Freeze). `_is_streak_alive()` ignores freezes and has no production caller.

**Critical Pitfall**: `get_latest_streak_counts()` returns raw stored values without freshness validation. Always use `streak_service.get_validated_streak_map()` (batch) or `get_current_streak()` (single).

### Streak Map Caching

Cached 5 min per user (`streaks:v3:<user_id>`, `StreakState` dicts from `get_streak_states`) via Django cache. Invalidated on commit by every path that writes logs or freeze events. Cache key centralized in `StreakService.cache_key(user_id)`. Uses async cache API (`cache.aget()`, `cache.aset()`, `cache.adelete()`).

### Flexible Streak Tracking (Feature 0017)

**Habit Fields**: `allowed_skip_days` (int, default=0), `exempt_weekdays` (JSONField, default=[]), `category` (optional, NOT managed via Telegram — Feature 0024), `notify_on_api_completion` (bool, default=False).

**Algorithm**: If gap > 1 day: filter out exempt weekday dates from gap → count remaining missed days → if `missed_days <= allowed_skip_days`: preserve streak, else break. Weekday numbering: `isoweekday()` (1=Mon, 7=Sun). Weekends = `[6, 7]`.

**Bot UI Flow**: name → weight → grace days (0-3) → exempt days (None/Weekends) → confirm. Editing adds an API notification step (Yes/No/Skip) before confirm.

**API Completion Notice** (issue #184): `POST /v1/habits/{id}/complete` and `/batch-complete` send one Telegram message per request, after the response, about the completed habits with `notify_on_api_completion` on (`src/bot/api_completion_notifier.py`). Bot and web completions send nothing. Best effort: failures are only logged. The message is deleted after 24 hours (issue #187): due times are rows in `telegram_message_deletions`, handled by the loop in `src/bot/message_deletion.py` that the FastAPI lifespan starts.

## Import Pattern

Always use singleton instances: `from src.core.repositories import user_repository, habit_repository, ...`

## Django Transactions

Use `transaction.atomic()` for multi-table operations. Wrap in `sync_to_async` for async contexts.

### Habit Completion Transaction

Wrap both reward progress updates AND habit log creation atomically. Without this: orphaned progress entries.

### Reward Progress Validation

**Do NOT** validate `pieces_earned` by counting HabitLogs — for recurring rewards, logs accumulate across cycles while progress tracks current cycle only.

## Code Quality & Linting

Before committing: run tests → self-review → fix → re-run → repeat until clean.

```bash
uv run ruff check src/ tests/        # Check (same scope as CI)
uv run ruff check src/ tests/ --fix  # Auto-fix
```

**Pitfall**: Background agents copy-paste full import blocks — always review for unused imports.

**Common issues**: Unused imports, ambiguous variable names (`l`, `O`, `I`), PEP 8 whitespace.

## Testing

```bash
uv run pytest tests/ -v                    # All tests
uv run pytest tests/test_file.py -v        # Specific file
uv run pytest --cov=src tests/             # Coverage
uv run pytest tests/ -v -m "not local_only"  # CI mode
```

**Bot handler tests**: Use `@patch` to mock repositories, `AsyncMock` for `reply_text`, `Mock(spec=Update)`.

**`@pytest.mark.local_only`**: Complex/long-running tests skipped in CI.

## Unified Reward System

All rewards are cumulative. `pieces_required=1` for instant, `>1` for multi-piece.

**3-State Workflow** (computed by `get_status()`, never set manually):
1. **Pending**: `pieces_earned < pieces_required`
2. **Achieved**: `pieces_earned >= pieces_required && !claimed` — counter frozen, cannot earn more
3. **Claimed**: `claimed == true` — after `mark_reward_claimed()` resets to 0

**Key methods**: `update_reward_progress()` (smart increment) | `mark_reward_claimed()` (reset + claim)

### Recurring vs One-Time Rewards

**Recurring** (`is_recurring=True`): After claiming, `mark_reward_claimed()` sets `claimed=False` so the reward immediately returns to PENDING status (fresh cycle). Stays visible in reward lists. `times_claimed` tracks total claims across cycles.

**One-time** (`is_recurring=False`): After claiming, `mark_reward_claimed()` sets `claimed=True` (CLAIMED status) and auto-deactivates the reward (`active=False`). Disappears from active reward lists.

**Key difference in code**: `"claimed": not reward.is_recurring` in `mark_reward_claimed()` (`src/services/reward_service.py`).

### Daily Frequency Control

`Reward.max_daily_claims`: NULL/0=unlimited, 1+=limit. Counts individual pieces (claimed+unclaimed). Rewards at limit or completed are excluded from lottery selection.

### Piece Value Field

`piece_value` is optional analytics metadata. **Do NOT** expose in Telegram bot flows.

## Caddy Deployment

**Architecture**: 2 containers — Web (Django+Bot+SQLite) + Caddy (auto HTTPS).

**Files**: `deployment/caddy/Caddyfile`, `deployment/docker/docker-compose.yml`, `.github/workflows/deploy-caddy.yml`.

**Deploy test gate (YER-250)**: the `test` job in `deploy-caddy.yml` calls `.github/workflows/ci.yml`, so deploy runs the same ruff, pytest, vitest, frontend build and Caddyfile checks as a pull request. The YER-203 SSH host-key pin check is a separate `ssh-pin` job; `build` waits for both. Check names appear as `Run Tests / <job name>`.

**Shared Caddy**: `habit_reward_caddy` fronts every `*.habitreward.org` site (lexi, dayforge, progrevstories, …). Deploys must never stop it.
- Never run `docker-compose down` in a deploy.
- Update with `up -d --pull never --remove-orphans`: it recreates only changed containers (normally `web`).
- Apply Caddyfile edits with `docker exec habit_reward_caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile`. Retry it, because a just-recreated Caddy may not have its admin API up yet.
- Mount the `caddy/` directory, not the single file. A single-file bind mount pins the old inode after the deploy re-extracts the Caddyfile, so reload would re-read stale config.
- Change the Caddyfile only through this repository. The deploy re-extracts the committed file, so an edit made on the server is lost on the next deploy.
- `habitreward.org` and `lexi.habitreward.org` cap request bodies (413 above the limit) and hold requests for up to 30s while their app restarts (`lb_try_duration`). A habit-reward deploy takes longer than that, so its first requests still get 502. Do not add `health_uri` to them: Caddy would keep answering 503 until the next probe after the app is back. Keep the lexi block in sync with `deployment/caddy/lexi.caddy` in the lexi repo.
- The `dayforge.habitreward.org` block must keep `handle /mcp*` → `host.docker.internal:8009` next to its catch-all `handle`. Day Forge's `deployment/caddy/dayforge.caddy` is the reference for that routing.
- The `Check Day Forge MCP route` step in `deploy-caddy.yml` fails the deploy when `/mcp/health` returns 404. Other failures only warn, because they belong to the Day Forge container.

**DB**: `/home/deploy/habit_reward_bot/data/db.sqlite3`. Backup: `cp data/db.sqlite3 backups/db_$(date +%Y%m%d).sqlite3`.

**Domain blocking**: Caddy catch-all (MUST come last) rejects non-configured domains with 444.

**Health checks**: `start_period=60s`, `--max-time 5` in curl. Keep Dockerfile and compose consistent.

## Bot Audit Logging

Log high-level events via `audit_log_service`: commands, habit completions, reward claims/reverts, significant clicks, errors. Do NOT log low-level operations.

```python
await maybe_await(audit_log_service.log_command(user_id=user.id, command="/start", snapshot={...}))
await maybe_await(audit_log_service.log_habit_completion(user_id=user.id, habit=habit, reward=reward, ...))
await maybe_await(audit_log_service.log_error(user_id=user.id, error_message=str(e), context={...}))
```

**Admin**: `/admin/core/botauditlog/` (read-only). **Retention**: 90 days (`cleanup_audit_logs` command).

## Django Admin

### ID Fields in Details View

Add `'id'` to `readonly_fields` and first fieldset in `src/core/admin.py`.

### Custom Actions

Admin runs in WSGI (sync). Never use `asyncio.run()` or async services — causes `RuntimeError: CurrentThreadExecutor`. Use pure Django ORM instead.

**Consistency**: Admin actions mirroring bot functionality must use same event types, fields, and audit logging. Always use enum constants (`BotAuditLog.EventType.HABIT_REVERTED`), never strings (typos → NULL).

**Best practices**: `select_related()`, `transaction.atomic()`, validate data, track success/failure counts, provide user feedback via Django messages.

## Web Login Status: String Returns & Enum Comparisons

- **Return values** from `check_status()`: plain strings for JSON serialization
- **Comparisons** in handlers/queries: `WebLoginRequest.Status.PENDING.value` for type safety

## HabitLog Ordering

Always order by `last_completed_date DESC`, never `timestamp DESC`. Backdated entries have newer timestamps but older completion dates — wrong ordering breaks streak display.

```python
# ✅ Good
HabitLog.objects.filter(...).latest("last_completed_date")
# ❌ Bad
HabitLog.objects.filter(...).latest("timestamp")
```

## Backdate Habit Completion Pattern

Users can log habits for past dates (up to 7 days back).

### Architecture

- **Repository**: `get_log_for_habit_on_date()` (duplicate check), `get_logs_for_habit_in_daterange()` (calendar)
- **Service**: `process_habit_completion(target_date=None)`, `calculate_streak_for_date()`
- **Handler**: `src/bot/handlers/backdate_handler.py` (ConversationHandler: SELECTING_HABIT → SELECTING_DATE → CONFIRMING)

### Key Design Decisions

**HabitLog fields**: `timestamp` (auto_now_add, when logged) vs `last_completed_date` (actual completion date, can be backdated).

**Validation**: 7-day limit, no future dates, no before-habit-creation, duplicate prevention per date.

**Streak**: `calculate_streak()` for today, `calculate_streak_for_date()` for backdated (different gap logic).

**Date picker**: Shows 7-day calendar with checkmarks on completed dates.

**Error handling**: Map service `ValueError` messages to localized user messages in handlers.

### Duplicate Handler Pitfalls

1. **Bridge vs ConversationHandler**: Callbacks handled by ConversationHandler entry points MUST NOT also appear in `bridge_command_callback` mapping in `menu_handler.py`. Already excluded: `menu_habits_edit`, `menu_rewards_claim`.

2. **menu_handler.py vs habit_done_handler.py**: Habit completion flow exists in TWO places with different context key prefixes (`habit_id` vs `menu_habit_id`). **Update BOTH** when modifying yesterday/backdate flow.

3. **cancel_handler**: Must check `update.callback_query` to decide between `edit_message_text()` or `reply_text()`.

### In-Memory Object Sync After DB Update in Loops

After DB update in a loop, sync the in-memory object too — otherwise subsequent iterations use stale values:
```python
await maybe_await(self.habit_log_repo.update(log.id, {"streak_count": new_streak}))
log.streak_count = new_streak  # ← sync the object
```
Affects: `_reconcile_sync()` in `src/services/habit_service.py`.

### Streak Recalculation

Backdating recalculates the stored `streak_count` of every later log of that habit and reconciles its freezes, in the same transaction (`_reconcile_sync()`).

## REST API (Feature 0022)

### Architecture

FastAPI alongside Django: `Mobile/Web Client → FastAPI (src/api/) → Service Layer → Django ORM → DB`. Combined ASGI entry point in `asgi.py`.

**Structure**: `src/api/main.py` (factory), `config.py` (JWT/CORS), `dependencies/auth.py` (JWT), `exceptions.py`, `v1/routers/` (endpoints).

### Running

```bash
uvicorn asgi:app --reload --port 8000
# Docs: /docs (Swagger), /redoc
```

### JWT Authentication

`POST /v1/auth/request-code` sends a code to Telegram; `POST /v1/auth/verify-code` returns `access_token` (15min) + `refresh_token` (7d). `POST /v1/auth/login` is disabled (410). Use `Authorization: Bearer <token>`. Refresh with `POST /v1/auth/refresh`. Logout doesn't blacklist tokens (TODO: Redis).

**Dependency**: `current_user: Annotated[User, Depends(get_current_active_user)]`

### Endpoints

- **Auth** `/v1/auth`: request-code, verify-code, refresh, logout
- **Users** `/v1/users`: me, update, settings
- **Habits** `/v1/habits`: CRUD, complete, batch-complete
- **Habit Logs** `/v1/habit-logs`: list, get, revert (DELETE)
- **Rewards** `/v1/rewards`: CRUD, progress, claim, toggle-active
- **Streaks** `/v1/streaks`: list, detail
- **Analytics** `/v1/analytics`: completion-rates, rankings, trends
- **Health**: `/health` (NOT `/v1/health`)

### Error Responses

Standardized: `{"error": {"code": "ERROR_CODE", "message": "...", "details": {}}}`. Custom exceptions: `UnauthorizedException` (401), `ForbiddenException` (403), `NotFoundException` (404), `ConflictException` (409), `ValidationException` (422).

### Configuration (.env)

`API_SECRET_KEY`, `API_ACCESS_TOKEN_EXPIRE_MINUTES=15`, `API_REFRESH_TOKEN_EXPIRE_DAYS=7`, `API_ALGORITHM=HS256`, `API_CORS_ORIGINS`.

The API fails closed too (issue #200): `APISettings.check_startup()` runs in `create_app()` and at the start of `start_web`, before migrations. With `DEBUG` off it refuses a missing or weak `API_SECRET_KEY` and any CORS entry that is not exactly `https://host[:port]` (so no `*`). `API_CORS_ORIGINS` is empty by default, and CORS credentials are off because the API never reads cookies. Do not move this check into Django settings: `collectstatic` in the image build and the bot process run without the key.

A new production variable must be added in three places: the `.env` step of `deploy-caddy.yml`, `KEYS` in `scripts/write_env_file.py`, and `docker-compose.yml`. `tests/scripts/test_write_env_file.py` fails if one is missed.

Django settings fail closed (YER-240): `DEBUG` defaults to `False`, and `SECRET_KEY` is required. A weak key (under 50 chars, under 5 unique chars, `django-insecure-...`, or a placeholder) is refused at startup and by `scripts/write_env_file.py`; it only warns when `DEBUG=True` is set explicitly. Rules: `src/habit_reward_project/secret_key.py`. Tests get both from `settings_test.py`.

### API Test Script

`scripts/test_api.sh`: 70+ assertions, multi-user isolation, error scenarios. Run with `./scripts/test_api.sh`.

## Claimed Rewards Feature (Feature 0035)

**Key patterns**:
- **Sorting**: When repository query has `.order_by()`, don't re-sort in service layer
- **Language detection**: Use pre-fetched `lang` everywhere — don't call `detect_language_from_telegram()` separately for errors
- **Imports**: All imports at top of handler files, not inline in functions
- **Test assertions**: Assert against exact `msg()` constants, not loose substrings
- **Silent fallbacks**: Log warnings for unexpected None values instead of silent `or 1`
- **DB-backed tests**: For critical query filters, write DB-backed integration tests alongside unit tests (mocked repos can't verify actual filtering)

## Web Interface Security Patterns (Feature 0036)

### Security Headers

`ContentSecurityPolicyMiddleware` (`src/web/middleware.py`) sets CSP, X-Content-Type-Options, X-Frame-Options, Referrer-Policy in production (`DEBUG=False`). CSP nonce via `request.csp_nonce` → `csp_nonce` context processor → `<meta name="csp-nonce">`.

### Tailwind 4 / Lightning CSS minifier strips spaces between filter functions

`filter: grayscale(1) opacity(0.5);` in source CSS minifies to `filter:grayscale()opacity(.5)` (no space) in the built bundle, which is invalid CSS — browsers silently drop the rule. Symptom: filter has no visual effect in production but works in dev (Vite serves un-minified source). Fix: split combined filter+opacity into separate properties — `filter: grayscale(1); opacity: 0.5;`. Verified with playwright/Chromium on the built bundle. (Encountered while implementing the muted streak emoji.)

Note: Vue 3's `:style` binding uses CSSOM property setting (`el.style[key] = value`), not parser-inserted `style=""` HTML attributes — so it's NOT subject to CSP `style-src-attr`. Existing `:style` bindings (progress bars, animations, transforms) work fine under our production CSP.

### CSS animation keyframes outrank static class properties on the same property

If a class sets `filter` / `opacity` / `transform` and another class on the same element runs an animation that also touches that property, the animation wins for as long as it's running (the user-agent treats `running animation` as a higher cascade origin). Symptom: `.foo { filter: grayscale(1) }` ignored because `.bar { animation: pulseGlow ... }` keyframes set `filter: brightness(...)`. Fix is to either drop the conflicting animation class on the same element (preferred) or design keyframes to not touch the property the static class needs. The streak-emoji muted state in `HabitCardContent.vue` drops `streakClass` when `completedToday` for exactly this reason — pulseGlow animates `filter` and `opacity`, which collides with `.streak-emoji-muted`.

### Authentication Endpoint Hardening

**Rate limiting**: All auth endpoints use `django-ratelimit`. Rate configurable via `settings.AUTH_RATE_LIMIT` (default `'10/m'`). Always pair `method=` with `@require_POST`/`@require_GET`. Dashboard actions: `settings.DASHBOARD_ACTION_RATE_LIMIT` (default `'60/m'`), shared `group="dashboard_action"`.

**Anti-enumeration**: Bot-login endpoint MUST NOT leak username existence. Both paths return identical `{token, expires_at}` + 200. Background work (DB write + Telegram send) runs in `_login_executor` (bounded ThreadPoolExecutor). `check_status()` reads both cache keys in one `cache.get_many()`, falls back to the DB only when both are missing, and adds random jitter on every path (50-200ms by default, `secrets.SystemRandom()`).

**Token replay prevention**: After confirmation, token status transitions `confirmed → used` atomically via `filter(token=..., status='confirmed').update(status='used')`.

**Token flow**: View receives POST → service looks up user (same path for known/unknown) → `secrets.token_urlsafe(32)` → `cache.set("wl_pending:{token}")` → for known users: `_login_executor.submit(DB write + Telegram send)` → return `{token, expires_at}` → frontend polls with exponential backoff (2s→30s cap) → bot confirms → next poll returns "confirmed" → `POST /complete/` → session created.

**Frontend polling** (`Login.vue`): Exponential backoff (2s, doubling to 30s, plus 0-1s jitter) via recursive `setTimeout` (NOT `setInterval`). Server's `expires_at` drives client-side expiry (floor 60s, cap 5min). Stops after 5 consecutive network failures.

**IP binding**: Tokens bound to originating IP via `LoginTokenIpBinding`. Both status and complete endpoints enforce IP matching.

**Thread pool**: `ThreadPoolExecutor(max_workers=WEB_LOGIN_THREAD_POOL_SIZE)` with semaphore-based circuit breaker (`_queue_slots`). HTTP 503 when queue full. Named done callback `_release_queue_slot`.

**Background failure**: `TelegramError` (temporary) → don't mark failed, let TTL expire. `InvalidToken`/`Forbidden` (permanent) → mark failed via `wl_failed:{token}` cache key. All cache writes wrapped in try/except.

### Repository Pattern in Web Views

Use repositories with `run_sync_or_async` in sync Django views. In tests, mock `run_sync_or_async` to avoid SQLite locking.

### Other Web Patterns

- **Telegram username recycling**: `update_telegram_username` clears from previous owner before assigning. `/start` always syncs username.
- **CSRF**: `Login.vue` reads the token from `<meta name="csrf-token">`; Inertia requests read the `csrftoken` cookie (`frontend/src/main.js`). Do NOT set `CSRF_COOKIE_HTTPONLY=True`: it would break the Inertia requests.
- **Batch queries**: Use batch queries for per-item aggregates. `get_latest_streak_counts()` uses Django `Subquery` for one-query streak fetch.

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
- `wl_pending` cache key set eagerly (before thread) by design — anti-enumeration.
- Cache TTL: `_cache_ttl_seconds(expires_at, min_ttl=1)` — always use this helper.
- `CacheManager.set` threshold check MUST be inside `_lock` to prevent race condition.

### Threading & Testing
- Mock Django cache across threads: patch `LocMemCache` class, not the proxy (thread-local connections).
- SQLite threading tests: use `RequestFactory` not `Client()`, mock `login()` and `call_async`.
- Bounded queue: `queue.Queue(maxsize=_MAX_QUEUED_LOGINS)` complements semaphore.
- Multi-threaded tests: apply `patch.object(...)` once on the main thread around thread start/join, never inside the worker. Per-thread patches on the same attribute interleave enter/exit and leak the real method to some workers.
- Login executor jobs outlive their test. `tests/web/conftest.py::_drain_login_executor` (autouse) shuts the executor down with `wait=True` and resets `_login_executor` after every web test. A test that runs the real executor outside `tests/web/` needs the same drain: move the fixture to the root `conftest.py`.
- Why it matters: the test DB is a shared-cache `:memory:` SQLite. When a leftover job writes to it during the next test, that test's write fails with `database table is locked`. SQLITE_LOCKED fails immediately and ignores the busy timeout.

### DB Patterns
- `mark_as_used()`: `SELECT FOR UPDATE` inside `transaction.atomic()` for row-level locking (PostgreSQL). SQLite: no-op but sequential via file lock.
- Token collision: retry with `IntegrityError` catch, write pending cache for new token.

### Named Constants
`TOKEN_BYTES=32`, `TOKEN_GENERATION_MAX_RETRIES=3`, `_MIN_FAILED_MARKER_TTL_SECONDS=60`. The cache failure threshold is the `CACHE_FAILURE_THRESHOLD` setting (default 5).

### Other
- Temporary vs permanent Telegram errors: only permanent (`InvalidToken`, `Forbidden`) mark request failed.
- SQLite system check: Warning for pool 2-10, Error for >10 (`web.E003`).
- Per-token rate limiting on `bot_login_status`: 10/m using token from URL path.
- `Login.vue` uses server's `expires_at` for client expiry (floor 60s, cap `LOGIN_EXPIRY_MS`).
- HTML escaping: store unescaped in DB, escape at output boundary in `_send_login_notification`.
- Exception chaining: `validate_iana_timezone` chains with `from e`.
- Keep `SECURITY.md` in sync with login flow changes.

### Web Test File Organization
- `tests/web/conftest.py` — shared fixtures
- `tests/web/test_middleware.py`, `test_dashboard_views.py`, `test_history_views.py`, `test_rewards_views.py`
- `tests/web/test_auth_views.py` — all auth/login flow tests
- `tests/web/test_cache_operations.py` — cache manager tests
- `tests/web/test_theme_views.py` — theme page & save tests
- `tests/web/test_timing_jitter.py`, `test_cleanup_command.py`

## Reward Chance Formula (feature 0048, streak only)

```
reward_chance(s) = min(REWARD_CHANCE_BASE + REWARD_CHANCE_STREAK_BONUS × (1 − e^(−(s−1)/REWARD_CHANCE_STREAK_TAU)), REWARD_CHANCE_CAP)
                 = min(20 + 30 × (1 − e^(−(s−1)/5.5)), 50)      # s = streak day being rolled, s ≤ 0 → 1
select_reward(effective_no_reward_probability = 100 − reward_chance(s))
```

- Constants are plain `settings.py` values, **not env-tunable**. `STREAK_REDUCTION_RATE` / `MIN_NO_REWARD_PROBABILITY` are gone; setting them only emits a `DeprecationWarning`.
- `Habit.weight` and `User.no_reward_probability` are kept in the DB but **do not affect the chance**. Weight only feeds dashboard "pts". The bot's "No Reward Probability" settings button is removed; `settings_no_reward_prob` stays registered (entry point + settings state) and answers with `NO_REWARD_PROB_DEPRECATED`.
- `HabitLog.total_weight_applied` still stores the effective no-reward % (`100 − p`), now fractional.
- Dashboard `rewardChance`: completed today → `round(100 − today_log.total_weight_applied)` (what actually applied); otherwise `round(reward_chance(next_streak))`, `next_streak = streak + 1` if alive else 1.

**Key files**: `src/services/reward_service.py` (`calculate_reward_chance`), `src/services/habit_service.py` (caller), `src/web/views/dashboard.py`, `tests/test_reward_chance.py`.

**Migration note**: Old `STREAK_MULTIPLIER_RATE` deprecated. Migration `0026` resets weights to 0.

## Streak Epoch (launch reset, migration 0031)

- `Habit.streak_epoch` (nullable `DateField`): logs dated before it never count as a streak predecessor; a log dated exactly on it has **effective streak 1** regardless of stored `streak_count`. Null = all history counts (habits created after 0031).
- Use `StreakService.counted_log(log, habit)` / `StreakService.effective_streak(log, habit)` whenever reading a predecessor's streak. Never rewrite pre-epoch or epoch-day `streak_count` rows: "longest streak" stats (`Max(streak_count)`) rely on them.
- `recalculate_streaks_after_backdate` starts at `max(backdate_date, epoch)` and skips the epoch-day log. Call the helpers via the `StreakService` class in `habit_service` (tests replace the `streak_service` instance with a `MagicMock`).
- Test fixtures that build `Mock()` habits for the streak engine must set `streak_epoch = None`.
- Streak cache key is `streaks:v3:{user_id}` (the cache is file-based and survives restarts; bump the version whenever the cached shape changes).

## Streak Freeze (feature 0048 PR B, migrations 0032, 0033)

- Data: `Habit.freeze_count` (0..`MAX_FREEZES_PER_HABIT`=1, DB check constraint) and `HabitFreezeEvent` (EARNED with state held/spent/forfeited; SPENT with `covered_date`, unique per habit and day). Invariant: `freeze_count == 1` iff a held EARNED exists or an untracked (admin) freeze is held; at most one held EARNED per habit. `0033` adds `uniq_habitlog_habit_day`; re-run the duplicate pre-flight on the production DB before deploying it.
- One gap engine in `streak_service`: `missed_days`, `evaluate_gap` (`GapOutcome` CONTINUE / FREEZE_SAVED / FREEZE_BURNED / RESET), `find_due_spend`, `freeze_usable_predicate` (a freeze won on day W covers only days after W; untracked = any day). Do not add another missed-day loop.
- Writers run as one transaction via `run_in_transaction` / `run_in_transaction_sync` (habit row locked, jittered retry, `ServiceBusyError` after the last try): completion (catch-up spend → streak → roll → freeze roll), revert, settings edits (`update_habit` reconciles), the burn job (`FreezeService.burn_due_freezes`, `src/bot/freeze_scheduler.py`) and admin Grant/Remove. Invalidate the streak cache with `transaction.on_commit`.
- Readers never write. `StreakService.get_streak_states` returns `StreakState` (streak, next_streak, effective freeze_count, freeze_used_for, freeze_at_risk) and predicts a spend the job has not done yet. `HabitResponse.freeze_count` in the API is the raw DB value; `/v1/streaks` and the web use the effective one.
- UI: bot strings `FREEZE_*`, `INFO_STREAK_FREEZE_LEGEND`, `ERROR_BUSY` (map busy errors with `format_service_error`, never string-match them); dates are `DD.MM` in the bot (`format_short_date`) and `17 Nov` on the web. Result flags (`freeze_won`, …) are compared with `is True` because tests pass `MagicMock` results.
- Admin: `HabitLogAdmin` / `HabitFreezeEventAdmin` deny writes only on their own views (`_on_own_view`); a blanket `has_delete_permission=False` blocks Habit/User delete cascades. `HabitAdmin.save_model` must never write `freeze_count`.

**Key files**: `src/services/freeze_service.py`, `src/services/streak_service.py`, `src/services/habit_service.py`, `src/bot/freeze_scheduler.py`, `src/core/admin.py`, tests `tests/test_streak_states.py`, `tests/test_freeze_burn_job.py`, `tests/test_freeze_reconciliation.py`, `tests/test_admin_freeze.py`.

## Claimed Rewards & `times_claimed` Counter

`RewardProgress.times_claimed` (PositiveIntegerField, default=0) tracks total claims. Incremented atomically via `F("times_claimed") + 1` in `mark_reward_claimed()`.

**Key files**: `src/core/models.py`, `src/models/reward_progress.py` (Pydantic), `src/services/reward_service.py`, `src/bot/formatters.py`, `src/bot/messages.py` (`LABEL_TIMES_CLAIMED`), `src/web/views/rewards.py`, `frontend/src/pages/Rewards.vue`. Migration: `0027` (backfills `times_claimed=1` for existing claimed rows).

**Decrement pattern**: Never check `progress.times_claimed > 0` on a stale Python object — use `filter(times_claimed__gt=0).update(times_claimed=F("times_claimed") - 1, ...)` to check and decrement atomically at the DB level. If 0 rows updated, fall back to update without decrement. Applied in `src/core/admin.py` (revert action) and `src/core/repositories.py` (`decrement_pieces_earned`).

**Query**: `get_ever_claimed_by_user()` filters `times_claimed__gt=0` (not `claimed=True`) — ensures recurring rewards appear even when `claimed` reset to False. Does NOT filter by `reward__active` or `reward__is_recurring`.

## Real-Time WebSocket (Feature 0038)

**Architecture**: FastAPI WebSocket endpoint at `/ws/updates/` with Django session auth. `ConnectionManager` (in-memory) maps `user_id → set[WebSocket]`. Habit service fires notifications via `_try_schedule_notify(user_id)` after completions/reverts (non-blocking).

**Key files**: `src/realtime/websocket.py` (endpoint, auth, rate limiting), `src/realtime/manager.py` (connection manager), `src/services/habit_service.py` (notification calls).

**Security layers**:
- Origin validation: missing Origin header → reject (no pass-through for non-browser clients)
- IP extraction: `_get_client_ip` returns `websocket.client`, which uvicorn sets to the real client IP behind Caddy
- Connection rate limiting: 10 connections/60s per IP
- Message rate limiting: 10 messages/60s per user (`_check_message_rate_limit`). Pong responses to server pings are excluded from rate limiting.
- Per-user limit: `MAX_CONNECTIONS_PER_USER=10`, global limit: `MAX_TOTAL_CONNECTIONS=100`

**Close codes**: `4401` (unauthenticated), `4403` (bad origin), `4429` (connection limit — both per-user and global), `1008` (message rate limit exceeded). Frontend `TERMINAL_CLOSE_CODES` includes `4401`, `4429`, `1008` to prevent reconnect attempts.

**Rate limit configuration**: Connection and message rate limits are read from the environment in `src/habit_reward_project/settings.py`, with defaults: `WEBSOCKET_CONNECTION_RATE_LIMIT=10`, `WEBSOCKET_CONNECTION_RATE_WINDOW=60`, `WEBSOCKET_MESSAGE_RATE_LIMIT=10`, `WEBSOCKET_MESSAGE_RATE_WINDOW=60`. They must be positive integers, or startup fails. To change one in production, add it to `environment:` in `deployment/docker/docker-compose.yml`; a value only in `.env` does not reach the container.

**Multi-process warning**: `_warn_if_multiprocess()` in `websocket.py` logs a warning on startup if `settings.WEB_CONCURRENCY > 1` — in-memory rate limiters are per-process and effective limits multiply by worker count.

**Frontend ping timeout**: `useRealtimeSync.js` tracks `lastPingTime` on ping receipt and checks every 10s — closes the connection if no ping received within 60s (triggers reconnect via `onclose`).

**Monitoring**: `ConnectionManager.get_stats()` returns `{"total_connections": ..., "users_connected": ...}` for health checks.

**Notification scheduling**: `_try_schedule_notify()` in `habit_service.py` wraps `asyncio.get_running_loop()` — catches `RuntimeError` only for missing event loop (sync context), re-raises unrelated `RuntimeError`s. Do NOT use broad `except RuntimeError: pass`.

**Testing pitfalls**:
- Integration tests using `TestClient.websocket_connect()` don't send Origin headers — must patch `_validate_origin` to return True
- Non-blocking `asyncio.create_task` notifications: verify coroutine identity via `coro.cr_code is _safe_notify_user.__code__` and user_id via `coro.cr_frame.f_locals["user_id"]`. Always `coro.close()` after inspection.
- Ping response from frontend uses `{type: "pong"}` structured format (not empty `{}`)
- Message rate limit test: after sending messages exceeding the limit, call `ws.receive_text()` to detect the server-side close (TestClient doesn't auto-raise on server close)

**Tests**: `tests/realtime/test_websocket.py` (endpoint + auth), `tests/realtime/test_manager.py` (connection manager), `tests/realtime/test_service_notifications.py` (service integration).
