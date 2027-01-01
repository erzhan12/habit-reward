---
paths:
  - "src/core/models.py"
  - "src/core/repositories.py"
  - "src/core/admin.py"
  - "src/services/habit_service.py"
  - "src/services/streak_service.py"
  - "src/services/freeze_service.py"
  - "src/services/transactions.py"
  - "src/services/analytics_service.py"
  - "src/bot/freeze_scheduler.py"
  - "src/bot/formatters.py"
  - "src/bot/handlers/*habit*.py"
  - "src/bot/handlers/backdate_handler.py"
  - "src/bot/handlers/menu_handler.py"
  - "src/bot/handlers/streak_handler.py"
  - "src/web/views/dashboard.py"
  - "src/web/views/streaks.py"
  - "src/api/v1/routers/habit*.py"
  - "src/api/v1/routers/streaks.py"
  - "tests/test_*streak*.py"
  - "tests/test_*freeze*.py"
  - "tests/test_backdate_habit.py"
  - "tests/test_habit_service.py"
---

# Habit Completion, Streak and Freeze Rules

## Streak Service Pattern

Three methods + one helper:
1. **`calculate_streak(user_id, habit_id)`** — For LOGGING: returns next streak value
2. **`get_current_streak(user_id, habit_id, user_timezone)`** — For DISPLAYING: validates freshness, returns 0 if broken
3. **`get_validated_streak_map(user_id, habits, user_timezone)`** — Batch display: streak projection of `get_streak_states`
4. **`trailing_streak_state()`** — Pure function behind #2 and #3 (gap engine + freeze prediction, see Streak Freeze). `_is_streak_alive()` ignores freezes and has no production caller.

**Critical Pitfall**: `get_latest_streak_counts()` returns raw stored values without freshness validation. Always use `streak_service.get_validated_streak_map()` (batch) or `get_current_streak()` (single).

## Streak Map Caching

Cached 5 min per user (`streaks:v3:<user_id>`, `StreakState` dicts from `get_streak_states`) via Django cache. Invalidated on commit by every path that writes logs or freeze events. Cache key centralized in `StreakService.cache_key(user_id)`. Reads and writes use the async cache API (`cache.aget()`, `cache.aset()`); invalidation is `cache.delete` in `transaction.on_commit`.

## Flexible Streak Tracking (Feature 0017)

**Habit Fields**: `allowed_skip_days` (int, default=0), `exempt_weekdays` (JSONField, default=[]), `category` (optional, NOT managed via Telegram — Feature 0024), `notify_on_api_completion` (bool, default=False).

**Algorithm**: If gap > 1 day: filter out exempt weekday dates from gap → count remaining missed days → if `missed_days <= allowed_skip_days`: preserve streak, else break. Weekday numbering: `isoweekday()` (1=Mon, 7=Sun). Weekends = `[6, 7]`.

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

### Streak Recalculation

Backdating recalculates the stored `streak_count` of every later log of that habit and reconciles its freezes, in the same transaction (`_reconcile_sync()`).
