"""Dashboard view — Today's habits with completion status."""

import logging
from datetime import date

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect
from django.views.decorators.http import require_POST
from django_ratelimit.core import is_ratelimited
from inertia import render as inertia_render

from src.bot.timezone_utils import get_user_today
from src.core.repositories import habit_log_repository
from src.services.habit_service import habit_service
from src.services.reward_service import reward_service
from src.services.streak_service import streak_service
from src.services.transactions import ServiceBusyError
from src.utils.async_compat import maybe_await

logger = logging.getLogger(__name__)

# Days of the chance curve sent to the web UI (feature 0049). The curve is flat
# at the cap well before this; the frontend clamps later days to the last entry.
CHANCE_CURVE_DAYS = 30


def _chance_curve() -> dict:
    """Rounded reward chance per streak day (index i = day i + 1) and the cap.

    Computed with the service formula so the frontend never duplicates it.
    """
    return {
        "curve": [
            round(reward_service.calculate_reward_chance(day))
            for day in range(1, CHANCE_CURVE_DAYS + 1)
        ],
        "cap": round(settings.REWARD_CHANCE_CAP),
    }


async def dashboard(request):
    """Main screen: list of today's habits with completion status."""
    user = request.user
    tz = user.timezone or "UTC"
    if not user.timezone:
        logger.warning("User %s has no timezone set, falling back to UTC", user.id)
    today = get_user_today(tz)

    # In async context, service returns coroutine via run_sync_or_async
    all_habits = await maybe_await(habit_service.get_all_active_habits(user.id))

    # Repository calls are async — await directly
    todays_logs = await habit_log_repository.get_todays_logs_by_user(
        str(user.id), target_date=today
    )
    completed_habit_ids = {log.habit_id for log in todays_logs}
    log_map = {log.habit_id: log for log in todays_logs}

    # Batch-fetch streak states (streak 0 if broken; freezes spent or predicted)
    states = await maybe_await(
        streak_service.get_streak_states(user.id, all_habits, tz)
    )

    # Whether a no-reward completion today was a real roll (issue #177). The roll
    # returns None without drawing when no active reward passes its filters
    # (completed, or at max_daily_claims), so use the same eligibility rules.
    # Best-effort: eligibility is evaluated now, at page load, not stored at roll
    # time, so reward changes or later wins today can change the answer.
    # Looked up once, and only when a rendered habit lost a roll at chance > 0.
    rendered_habit_ids = {habit.id for habit in all_habits}
    has_drawable_rewards = False
    if any(
        not log.got_reward
        and log.habit_id in rendered_habit_ids
        and round(100 - log.total_weight_applied) > 0
        for log in todays_logs
    ):
        has_drawable_rewards = bool(
            await maybe_await(reward_service.has_drawable_rewards(user.id, todays_logs))
        )

    # Build habit list with streak and completion info
    habits = []
    completed_count = 0
    total_points = 0

    for habit in all_habits:
        state = states.get(habit.id)
        streak = state.streak if state else 0
        is_completed = habit.id in completed_habit_ids
        if is_completed:
            completed_count += 1
            total_points += habit.weight

        log = log_map.get(habit.id)
        today_result = None
        if is_completed and log is not None:
            reward_name = log.reward.name if log.reward_id and log.reward else None
            # The chance that actually applied: the stored no-reward % snapshot.
            reward_chance = round(100 - log.total_weight_applied)
            # No roll happened at 0% or with nothing eligible to draw (see above).
            rolled = bool(log.got_reward) or (reward_chance > 0 and has_drawable_rewards)
            today_result = {
                "gotReward": bool(log.got_reward),
                "rewardName": reward_name if log.got_reward else None,
                "rolled": rolled,
            }
            next_streak = streak + 1
        else:
            # Chance of the next completion (feature 0048: streak only).
            next_streak = state.next_streak if state else 1
            reward_chance = round(reward_service.calculate_reward_chance(next_streak))

        habits.append({
            "id": habit.id,
            "name": habit.name,
            "weight": habit.weight,
            "streak": streak,
            "completedToday": is_completed,
            "rewardChance": reward_chance,
            "nextStreak": next_streak,
            "todayResult": today_result,
            "freezeCount": state.freeze_count if state else 0,
            "freezeUsedFor": state.freeze_used_for.isoformat() if state and state.freeze_used_for else None,
            "freezeAtRisk": bool(state and state.freeze_at_risk),
        })

    # Sort: incomplete first, then completed
    habits.sort(key=lambda h: h["completedToday"])

    completion_flash = request.session.pop("_completion_flash", None)

    return inertia_render(request, "Dashboard", props={
        "habits": habits,
        "stats": {
            "completedToday": completed_count,
            "totalToday": len(all_habits),
            "totalPointsToday": total_points,
        },
        "completionFlash": completion_flash,
        "chance": _chance_curve(),
    })


def _dashboard_action_ratelimited(request):  # Sync helper for cache access from async view
    return is_ratelimited(
        request,
        group="dashboard_action",
        key="user",
        rate=settings.DASHBOARD_ACTION_RATE_LIMIT,
        method="POST",
        increment=True,
    )


def _web_date(day) -> str:
    """Short web date label, e.g. "17 Nov"."""
    return f"{day.day} {day.strftime('%b')}"


def _freeze_flash(result) -> tuple[dict, str]:
    """Freeze fields and text lines for the completion flash (feature 0048).

    Compares with ``is True``: tests pass Mock results whose attributes are truthy
    and not JSON-serialisable, and the session must stay JSON.
    """
    covered = result.freeze_covered_date
    covered = covered if isinstance(covered, date) else None
    fields = {
        "freeze_won": result.freeze_won is True,
        "freeze_used": result.freeze_used is True and covered is not None,
        "freeze_burned": result.freeze_burned is True and covered is not None,
        "freeze_covered_date": covered.isoformat() if covered else None,
    }
    lines = []
    if fields["freeze_used"]:
        lines.append(f"❄️ Freeze covered {_web_date(covered)} — streak saved.")
    elif fields["freeze_burned"]:
        lines.append(f"❄️ Freeze was used for {_web_date(covered)}, but you missed more days — streak reset.")
    if fields["freeze_won"]:
        lines.append("❄️ You earned a streak freeze!")
    if result.freeze_returned is True:
        lines.append("❄️ Freeze returned.")
    return fields, "".join(f" {line}" for line in lines)


@require_POST
async def complete_habit(request, habit_id):
    """Mark a habit as completed for today."""
    if await sync_to_async(_dashboard_action_ratelimited)(request):
        messages.error(request, "Too many requests. Please wait a moment and try again.")
        return redirect("/")

    try:
        habit_id = int(habit_id)
    except (ValueError, TypeError):
        logger.warning("Invalid habit_id format: %s", habit_id)
        messages.error(request, "Invalid habit ID")
        return redirect("/")

    user = request.user

    habit = await maybe_await(habit_service.get_habit_by_id(user.id, habit_id))
    if not habit:
        logger.warning("User %s attempted to complete habit %s (not found or unauthorized)", user.id, habit_id)
        return redirect("/")

    try:
        result = await maybe_await(habit_service.process_habit_completion(
            user_telegram_id=user.telegram_id,
            habit_name=habit.name,
            user_timezone=user.timezone or "UTC",
        ))
        freeze_fields, freeze_text = _freeze_flash(result)
        if result.got_reward and result.reward:
            reward_message = f"Reward: {result.reward.name}"
            pieces_earned = None
            pieces_required = None
            if result.cumulative_progress:
                pieces_required = (
                    result.cumulative_progress.get_pieces_required()
                    if hasattr(result.cumulative_progress, "get_pieces_required")
                    else getattr(result.cumulative_progress, "pieces_required", None)
                )
                pieces_earned = getattr(result.cumulative_progress, "pieces_earned", None)
                if pieces_required is not None and pieces_earned is not None:
                    reward_message = (
                        f"{reward_message} ({pieces_earned}/{pieces_required})"
                    )

            flash_data = {
                "text": f"Habit completed. {reward_message}{freeze_text}",
                "got_reward": True,
                "reward_name": result.reward.name,
            }
            if pieces_earned is not None:
                flash_data["pieces_earned"] = pieces_earned
            if pieces_required is not None:
                flash_data["pieces_required"] = pieces_required
            request.session["_completion_flash"] = {**flash_data, **freeze_fields}
        else:
            request.session["_completion_flash"] = {
                "text": f"Habit completed. No reward this time.{freeze_text}",
                "got_reward": False,
                **freeze_fields,
            }
    except ValueError as e:
        logger.warning("Habit completion failed: %s", e)
        messages.error(request, str(e))
    except ServiceBusyError:
        logger.warning("Habit completion busy for user %s", user.id)
        messages.error(request, "Busy, please try again.")

    return redirect("/")


@require_POST
async def revert_habit(request, habit_id):
    """Revert the most recent completion of a habit."""
    if await sync_to_async(_dashboard_action_ratelimited)(request):
        messages.error(request, "Too many requests. Please wait a moment and try again.")
        return redirect("/")

    try:
        habit_id = int(habit_id)
    except (ValueError, TypeError):
        logger.warning("Invalid habit_id format: %s", habit_id)
        messages.error(request, "Invalid habit ID")
        return redirect("/")

    user = request.user

    habit = await maybe_await(habit_service.get_habit_by_id(user.id, habit_id))
    if not habit:
        logger.warning("User %s attempted to revert habit %s (not found or unauthorized)", user.id, habit_id)
        return redirect("/")

    try:
        result = await maybe_await(habit_service.revert_habit_completion(
            user_telegram_id=user.telegram_id,
            habit_id=habit_id,
        ))
        revoked_text = " Earned freeze removed." if result.freeze_revoked is True else ""
        if result.reward_reverted:
            reward_message = f"Habit undone. Reward removed: {result.reward_name or 'Unknown'}"
            if result.reward_progress:
                pieces_required = (
                    result.reward_progress.get_pieces_required()
                    if hasattr(result.reward_progress, "get_pieces_required")
                    else getattr(result.reward_progress, "pieces_required", None)
                )
                pieces_earned = getattr(result.reward_progress, "pieces_earned", None)
                if pieces_required is not None and pieces_earned is not None:
                    reward_message = (
                        f"{reward_message} ({pieces_earned}/{pieces_required})"
                    )
            messages.info(request, f"{reward_message}{revoked_text}")
        else:
            messages.success(request, f"Habit undone.{revoked_text}")
    except ValueError as e:
        logger.warning("Habit revert failed: %s", e)
        messages.error(request, str(e))
    except ServiceBusyError:
        logger.warning("Habit revert busy for user %s", user.id)
        messages.error(request, "Busy, please try again.")

    return redirect("/")
