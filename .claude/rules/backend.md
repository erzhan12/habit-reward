---
paths:
  - "src/core/**"
  - "src/services/**"
  - "src/models/**"
  - "src/utils/**"
  - "src/dashboard/**"
  - "src/bot/main.py"
  - "scripts/*.py"
  - "tests/services/**"
  - "tests/test_*.py"
---

# Backend Rules (repositories, services, admin)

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

## Repository Pattern

All DB operations go through repository classes in `src/core/repositories.py`. Never query Django ORM directly from handlers or services.

```python
from src.core.repositories import (
    user_repository, habit_repository, habit_log_repository,
    reward_repository, reward_progress_repository
)
```

### Django ORM Repository Pattern

Repository methods use `sync_to_async` to bridge sync Django ORM with async handlers. The `*_sync` variants are for code that already runs synchronously inside one transaction (see Django Transactions).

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

## Import Pattern

Always use singleton instances: `from src.core.repositories import user_repository, habit_repository, ...`

## Service Layer

Business logic in `src/services/`: `habit_service.py`, `streak_service.py`, `freeze_service.py`, `reward_service.py`, `analytics_service.py`, `audit_log_service.py`; `transactions.py` holds the transaction helpers. Services coordinate between repositories — no direct DB calls.

### Multi-User Service Pattern

Service methods require `user_id`. Always: get user → pass `user.id` to service methods.

```python
user = await maybe_await(user_repository.get_by_telegram_id(telegram_id))
habits = await maybe_await(habit_service.get_all_active_habits(user.id))
```

### Sorting

When a repository query has `.order_by()`, don't re-sort in the service layer.

## Django Transactions

Use `transaction.atomic()` for multi-table operations. Wrap in `sync_to_async` for async contexts. Anything that touches streaks, freezes, reward progress or habit logs together goes through `run_in_transaction` / `run_in_transaction_sync` (`src/services/transactions.py`): one sync function, one transaction, retried when the database is locked.

### Habit Completion Transaction

Reward progress updates AND habit log creation commit together (`HabitService._commit_completion_sync`). Without this: orphaned progress entries.

### Reward Progress Validation

**Do NOT** validate `pieces_earned` by counting HabitLogs — for recurring rewards, logs accumulate across cycles while progress tracks current cycle only.

### In-Memory Object Sync After DB Update in Loops

After DB update in a loop, sync the in-memory object too — otherwise subsequent iterations use stale values:
```python
self.habit_log_repo.set_streak_count_sync(log.id, new_streak)
log.streak_count = new_streak  # ← sync the object
```
Affects: `_reconcile_sync()` in `src/services/habit_service.py`.

## HabitLog Ordering

To find a habit's latest log, order by `last_completed_date DESC`, never `timestamp DESC`. Backdated entries have newer timestamps but older completion dates — wrong ordering breaks streak display.

```python
# ✅ Good
HabitLog.objects.filter(...).latest("last_completed_date")
# ❌ Bad
HabitLog.objects.filter(...).latest("timestamp")
```

## Django Admin

### ID Fields in Details View

Add `'id'` to `readonly_fields` and first fieldset in `src/core/admin.py`.

### Custom Actions

Admin runs in WSGI (sync). Never use `asyncio.run()` or async services — causes `RuntimeError: CurrentThreadExecutor`. Call the services' sync functions through `run_in_transaction_sync`, as `revert_selected_logs` does, or use the plain Django ORM.

**Consistency**: Admin actions mirroring bot functionality must use same event types, fields, and audit logging. Always use enum constants (`BotAuditLog.EventType.HABIT_REVERTED`), never strings (typos → NULL).

**Best practices**: `select_related()`, `transaction.atomic()`, validate data, track success/failure counts, provide user feedback via Django messages.
