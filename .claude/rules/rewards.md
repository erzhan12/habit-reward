---
paths:
  - "src/core/models.py"
  - "src/core/repositories.py"
  - "src/core/admin.py"
  - "src/services/habit_service.py"
  - "src/services/reward_service.py"
  - "src/models/reward*.py"
  - "src/bot/formatters.py"
  - "src/bot/handlers/reward_handlers.py"
  - "src/bot/handlers/menu_handler.py"
  - "src/bot/handlers/settings_handler.py"
  - "src/web/views/dashboard.py"
  - "src/web/views/rewards.py"
  - "src/api/v1/routers/rewards.py"
  - "tests/test_*reward*.py"
  - "tests/services/test_reward*.py"
---

# Reward Rules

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

## Claimed Rewards & `times_claimed` Counter

`RewardProgress.times_claimed` (PositiveIntegerField, default=0) tracks total claims. Incremented atomically via `F("times_claimed") + 1` in `mark_reward_claimed()`.

**Key files**: `src/core/models.py`, `src/models/reward_progress.py` (Pydantic), `src/services/reward_service.py`, `src/bot/formatters.py`, `src/bot/messages.py` (`LABEL_TIMES_CLAIMED`), `src/web/views/rewards.py`, `frontend/src/pages/Rewards.vue`. Migration: `0027` (backfills `times_claimed=1` for existing claimed rows).

**Decrement pattern**: Never check `progress.times_claimed > 0` on a stale Python object — use `filter(times_claimed__gt=0).update(times_claimed=F("times_claimed") - 1, ...)` to check and decrement atomically at the DB level. If 0 rows updated, fall back to update without decrement. Applied in `src/core/repositories.py` (`decrement_pieces_earned_sync`), which every revert, including the admin action, goes through.

**Query**: `get_ever_claimed_by_user()` filters `times_claimed__gt=0` (not `claimed=True`) — ensures recurring rewards appear even when `claimed` reset to False. Does NOT filter by `reward__active` or `reward__is_recurring`.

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
