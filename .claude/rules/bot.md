---
paths:
  - "src/bot/**"
  - "tests/bot/**"
  - "tests/test_bot_handlers.py"
  - "tests/test_habit_edit_*.py"
  - "tests/test_audit_logs.py"
---

# Telegram Bot Rules

## User Validation Pattern

All Telegram bot command handlers MUST validate user exists and is active before processing.

```python
telegram_id = str(update.effective_user.id)
lang = await get_message_language_async(telegram_id, update)
user = await maybe_await(user_repository.get_by_telegram_id(telegram_id))
if not user:
    await update.message.reply_text(msg('ERROR_USER_NOT_FOUND', lang))
    return
if not user.is_active:
    await update.message.reply_text(msg('ERROR_USER_INACTIVE', lang))
    return
```

## Message Management & Multi-lingual Support

All user-facing strings MUST use `msg()` from `src/bot/messages.py`. Never hardcode strings. Supported languages: `en`, `ru`, `kk`.

```python
from src.bot.messages import msg
from src.bot.language import get_message_language_async
lang = await get_message_language_async(telegram_id, update)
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

## Duplicate Handler Pitfalls

1. **Bridge vs ConversationHandler**: Callbacks handled by ConversationHandler entry points MUST NOT also appear in `bridge_command_callback` mapping in `menu_handler.py`. Already excluded: `menu_habits_edit`, `menu_habits_remove`, `menu_rewards_claim`.

2. **menu_handler.py vs habit_done_handler.py**: Habit completion flow exists in TWO places with different context key prefixes (`habit_id` vs `menu_habit_id`). **Update BOTH** when modifying yesterday/backdate flow.

3. **cancel_handler** (`habit_done_handler.py`): Must check `update.callback_query` to decide between `edit_message_text()` or `reply_text()`.

## Logging Pattern

All handlers MUST include info-level logging. Use `logger = logging.getLogger(__name__)`.

**Emoji Legend** (use consistently):
- 📨 Incoming message | 🖱️ Callback/click | ✏️ Text input | 🎯 Selection
- 🎁 Claim reward | 🔄 Status change | 📝 Parameters | 🔍 Query results
- ⚙️ Processing | ✅ Success | 🔥 Streak | ℹ️ Info
- ⚠️ Warning | ❌ Error | 📤 Outgoing response

## Bot Audit Logging

Log high-level events via `audit_log_service`: commands, habit completions, reward claims/reverts, significant clicks, errors. Do NOT log low-level operations.

```python
await maybe_await(audit_log_service.log_command(user_id=user.id, command="/start", snapshot={...}))
await maybe_await(audit_log_service.log_habit_completion(user_id=user.id, habit=habit, reward=reward, ...))
await maybe_await(audit_log_service.log_error(user_id=user.id, error_message=str(e), context={...}))
```

**Admin**: `/admin/core/botauditlog/` (read-only). **Retention**: 90 days (`cleanup_audit_logs` command).

## JobQueue and unhandled errors (issue #211)

- Build every `Application` with `.job_queue(IsolatedJobQueue())` (`src/bot/job_queue.py`). In webhook mode the scheduler starts inside a request that Django runs through `async_to_sync`; with PTB's own `JobQueue` a job inherits that request's finished executor and every `sync_to_async` call in it fails with `CurrentThreadExecutor already quit or is broken`. Do not work around it with `thread_sensitive=False`.
- `register_error_handler` (`src/bot/error_handler.py`) is called in both start modes (`webhook_handler.py`, `main.py`). It logs the job name or the update and user ids, never the message text.
- Test a job through a real webhook request, not only by calling its function: `tests/test_webhook_job_context.py`.

## Habit flows

**Bot UI Flow**: name → weight → grace days (0-3) → exempt days (None/Weekends/Custom) → confirm. Editing adds an API notification step (Yes/No/Skip) before confirm.

**API Completion Notice** (issue #184): `POST /v1/habits/{id}/complete` and `/batch-complete` send one Telegram message per request, after the response, about the completed habits with `notify_on_api_completion` on (`src/bot/api_completion_notifier.py`). Bot and web completions send nothing. Best effort: failures are only logged. The message is deleted after 24 hours (issue #187): due times are rows in `telegram_message_deletions`, handled by the loop in `src/bot/message_deletion.py` that the FastAPI lifespan starts.

## Handler conventions (Feature 0035)

- **Language detection**: Use pre-fetched `lang` everywhere — don't call `detect_language_from_telegram()` separately for errors
- **Imports**: All imports at top of handler files, not inline in functions
- **Silent fallbacks**: Log warnings for unexpected None values instead of silent `or 1`
