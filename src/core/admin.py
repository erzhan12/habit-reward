"""Django admin configuration for habit reward models."""

import logging

from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from src.bot.timezone_utils import get_user_today
from src.core.models import (
    APIKey,
    BotAuditLog,
    Habit,
    HabitFreezeEvent,
    HabitLog,
    Reward,
    RewardProgress,
    User,
)
from src.services.freeze_service import freeze_service
from src.services.habit_service import habit_service
from src.services.transactions import ServiceBusyError, run_in_transaction_sync

logger = logging.getLogger(__name__)


def _on_own_view(model_admin, request) -> bool:
    """True when the request is one of this ModelAdmin's own admin views.

    Write permissions are denied only there: Django also asks a related model's admin
    for delete permission when a Habit or User delete cascades to it, and that
    cascade must keep working (feature 0048). Relies on Django admin's standard URL
    names (``{app_label}_{model_name}_*``); a custom view with another name falls
    through to the default permission and would allow deletes.
    """
    match = getattr(request, "resolver_match", None)
    opts = model_admin.model._meta
    prefix = f"{opts.app_label}_{opts.model_name}_"
    return bool(match and match.url_name and match.url_name.startswith(prefix))


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Admin interface for User model extending Django's UserAdmin.

    Extends Django's built-in UserAdmin to include Telegram-specific fields
    while maintaining all standard Django authentication features.
    """

    # List display with both Django auth and custom fields
    list_display = ['username', 'telegram_id', 'name', 'is_active', 'language', 'timezone', 'theme', 'is_staff', 'date_joined']
    list_filter = ['is_active', 'is_staff', 'is_superuser', 'language', 'timezone', 'theme', 'date_joined']
    search_fields = ['username', 'telegram_id', 'name', 'email']
    readonly_fields = ['date_joined', 'updated_at', 'last_login']
    ordering = ['-date_joined']

    # Customize fieldsets to include Telegram fields
    fieldsets = (
        (None, {
            'fields': ('username', 'password')
        }),
        ('Telegram Information', {
            'fields': ('telegram_id', 'name', 'language', 'timezone', 'theme')
        }),
        ('Personal info', {
            'fields': ('first_name', 'last_name', 'email')
        }),
        ('Permissions', {
            'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions'),
        }),
        ('Important dates', {
            'fields': ('last_login', 'date_joined', 'updated_at'),
        }),
    )

    # Add fieldsets for creating new users
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('username', 'telegram_id', 'name', 'language', 'password1', 'password2'),
        }),
        ('Permissions', {
            'fields': ('is_active', 'is_staff', 'is_superuser'),
        }),
    )


@admin.register(Habit)
class HabitAdmin(admin.ModelAdmin):
    """Admin interface for Habit model."""

    list_display = [
        'name', 'user', 'weight', 'category', 'active', 'notify_on_api_completion', 'freeze_count', 'created_at'
    ]
    list_filter = ['active', 'notify_on_api_completion', 'category', 'created_at', 'user']
    search_fields = ['name', 'category', 'user__name', 'user__telegram_id']
    # freeze_count changes only through the Grant/Remove actions (habit row locked).
    readonly_fields = ['id', 'freeze_count', 'created_at', 'updated_at']
    ordering = ['user', 'name']
    autocomplete_fields = ['user']
    actions = ['grant_freeze', 'remove_freeze']

    fieldsets = (
        ('Habit Information', {
            'fields': (
                'id', 'user', 'name', 'weight', 'category', 'active',
                'notify_on_api_completion', 'freeze_count',
            )
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    def save_model(self, request, obj, form, change):
        """Save only the edited form fields, never ``freeze_count``.

        A full save would write back the freeze count loaded with the form and
        undo a spend the burn job made meanwhile.
        """
        if not change:
            return super().save_model(request, obj, form, change)
        fields = [name for name in form.changed_data if name != 'freeze_count']
        if fields:
            obj.save(update_fields=[*fields, 'updated_at'])

    def _freeze_action(self, request, queryset, fn, verb):
        done, skipped, busy = [], [], []
        for habit in queryset:
            try:
                (done if run_in_transaction_sync(fn, habit.id) else skipped).append(habit.name)
            except ServiceBusyError:
                busy.append(habit.name)
        if done:
            self.message_user(request, f"Freeze {verb}: {', '.join(done)}", messages.SUCCESS)
        if skipped:
            reason = "inventory full" if verb == "granted" else "no freeze held"
            self.message_user(request, f"Skipped ({reason}): {', '.join(skipped)}", messages.WARNING)
        if busy:
            self.message_user(request, f"Database busy, try again: {', '.join(busy)}", messages.ERROR)

    @admin.action(description='Grant a streak freeze')
    def grant_freeze(self, request, queryset):
        self._freeze_action(request, queryset, freeze_service.admin_grant_sync, "granted")

    @admin.action(description='Remove the streak freeze')
    def remove_freeze(self, request, queryset):
        self._freeze_action(request, queryset, freeze_service.admin_remove_sync, "removed")


@admin.register(HabitFreezeEvent)
class HabitFreezeEventAdmin(admin.ModelAdmin):
    """Read-only history of freezes won and spent (feature 0048)."""

    list_display = ['habit', 'user', 'event_type', 'state', 'earned_on', 'covered_date', 'created_at']
    list_filter = ['event_type', 'state']
    search_fields = ['habit__name', 'user__name', 'user__telegram_id']
    ordering = ['-created_at']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        if _on_own_view(self, request):
            return False
        return super().has_delete_permission(request, obj)


@admin.register(Reward)
class RewardAdmin(admin.ModelAdmin):
    """Admin interface for Reward model."""

    list_display = ['name', 'user', 'weight', 'pieces_required', 'piece_value', 'max_daily_claims', 'is_recurring', 'active', 'created_at']
    list_filter = ['active', 'is_recurring', 'created_at', 'user']
    search_fields = ['name', 'user__name', 'user__telegram_id']
    readonly_fields = ['created_at', 'updated_at']
    ordering = ['user', 'name']
    autocomplete_fields = ['user']

    fieldsets = (
        ('Reward Information', {
            'fields': ('user', 'name', 'weight', 'pieces_required', 'piece_value', 'is_recurring', 'active'),
            'description': 'is_recurring: If True, reward can be claimed multiple times. If False, reward auto-deactivates after first claim.'
        }),
        ('Daily Frequency Control', {
            'fields': ('max_daily_claims',),
            'description': 'Maximum times this reward can be claimed per day. Leave empty or set to 0 for unlimited daily claims.'
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )


@admin.register(RewardProgress)
class RewardProgressAdmin(admin.ModelAdmin):
    """Admin interface for RewardProgress model."""

    list_display = ['user', 'reward', 'pieces_earned', 'get_pieces_required', 'get_status', 'claimed', 'updated_at']
    list_filter = ['claimed', 'updated_at']
    search_fields = ['user__name', 'user__telegram_id', 'reward__name']
    readonly_fields = ['get_status', 'get_pieces_required', 'get_progress_percent', 'created_at', 'updated_at']
    ordering = ['-updated_at']
    autocomplete_fields = ['user', 'reward']

    fieldsets = (
        ('Progress Information', {
            'fields': ('user', 'reward', 'pieces_earned', 'claimed')
        }),
        ('Computed Fields', {
            'fields': ('get_status', 'get_pieces_required', 'get_progress_percent'),
            'classes': ('collapse',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    def get_status(self, obj):
        """Display status from computed method."""
        return obj.get_status().label
    get_status.short_description = 'Status'

    def get_pieces_required(self, obj):
        """Display pieces_required from computed method."""
        return obj.get_pieces_required()
    get_pieces_required.short_description = 'Pieces Required'

    def get_progress_percent(self, obj):
        """Display progress percentage."""
        return f"{obj.get_progress_percent():.1f}%"
    get_progress_percent.short_description = 'Progress'


@admin.register(HabitLog)
class HabitLogAdmin(admin.ModelAdmin):
    """Admin interface for HabitLog model."""

    list_display = ['user', 'habit', 'last_completed_date', 'timestamp', 'streak_count', 'got_reward', 'reward']
    list_filter = ['got_reward', 'last_completed_date', 'timestamp']
    search_fields = ['user__name', 'user__telegram_id', 'habit__name']
    readonly_fields = ['timestamp', 'created_at']
    ordering = ['-timestamp']
    date_hierarchy = 'timestamp'
    autocomplete_fields = ['user', 'habit', 'reward']
    actions = ['revert_selected_logs']

    fieldsets = (
        ('Log Information', {
            'fields': ('user', 'habit', 'reward', 'timestamp', 'last_completed_date')
        }),
        ('Metrics', {
            'fields': ('got_reward', 'streak_count', 'habit_weight', 'total_weight_applied')
        }),
    )

    def created_at(self, obj):
        """Alias for timestamp (for consistency)."""
        return obj.timestamp
    created_at.short_description = 'Created At'

    # Read-only except for the revert action (feature 0048): creating, re-dating or
    # deleting a log here would skip freeze settlement and reconciliation.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        if _on_own_view(self, request):
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions

    @admin.action(description='Revert selected habit logs (and reward progress)')
    def revert_selected_logs(self, request, queryset):
        """Custom admin action to properly revert habit logs.

        This action calls habit_service.revert_habit_completion() for each selected log,
        which ensures proper rollback of reward progress and maintains data integrity.
        """
        # Optimize queries by prefetching related objects
        queryset = queryset.select_related('user', 'habit', 'reward')

        success_count = 0
        failed_count = 0
        error_messages = []

        for log in queryset:
            try:
                # Validate that log has required relationships
                if not log.user:
                    failed_count += 1
                    error_msg = f"Log #{log.id}: Missing user"
                    error_messages.append(error_msg)
                    logger.warning(f"⚠️ {error_msg}")
                    continue

                if not log.habit:
                    failed_count += 1
                    error_msg = f"Log #{log.id}: Missing habit"
                    error_messages.append(error_msg)
                    logger.warning(f"⚠️ {error_msg}")
                    continue

                # Revert the log using synchronous Django ORM
                # This bypasses the async service layer to avoid event loop conflicts
                user = log.user
                habit = log.habit
                reward = log.reward

                logger.info(
                    f"🔄 Admin reverting log #{log.id} for user {user.telegram_id}, habit {habit.id}"
                )

                # Shared undo transaction (feature 0048 §6): revokes a freeze won by this
                # log, reconciles freeze spends and later streaks, rolls back the reward.
                log_id = log.id
                habit_name = habit.name
                got_reward = log.got_reward
                today = get_user_today(user.timezone or "UTC")

                def _revert_and_audit(log_id=log_id, user=user, habit=habit, reward=reward,
                                      habit_name=habit_name, got_reward=got_reward, today=today):
                    revert = habit_service._revert_log_sync(
                        log_id, user.id, bool(got_reward and reward), today
                    )
                    snapshot = {
                        'habit_name': habit_name,
                        'log_id': log_id,
                        'freeze_revoked': revert.freeze_revoked,
                    }
                    progress = revert.reward_progress
                    if got_reward and reward and progress is not None:
                        snapshot.update({
                            'reward_name': reward.name,
                            'pieces_earned': progress.pieces_earned,
                            'pieces_required': reward.pieces_required,
                            'claimed': progress.claimed,
                        })
                    elif got_reward and reward:
                        logger.warning(f"⚠️ Reward progress not found for log #{log_id}, skipping decrement")
                    BotAuditLog.objects.create(
                        user=user,
                        event_type=BotAuditLog.EventType.HABIT_REVERTED,
                        habit=habit,
                        reward=reward if got_reward else None,
                        snapshot=snapshot,
                    )

                run_in_transaction_sync(_revert_and_audit)

                success_count += 1
                logger.info(
                    f"✅ Successfully reverted log #{log_id} for habit '{habit_name}'"
                )

            except ValueError as e:
                failed_count += 1
                error_msg = f"Log #{log.id}: {str(e)}"
                error_messages.append(error_msg)
                logger.error(f"❌ {error_msg}")

            except Exception as e:
                failed_count += 1
                error_msg = f"Log #{log.id}: Unexpected error - {str(e)}"
                error_messages.append(error_msg)
                logger.error(f"❌ {error_msg}", exc_info=True)

        # Display results to admin user
        if failed_count == 0:
            # Full success
            self.message_user(
                request,
                f"Successfully reverted {success_count} habit log(s).",
                messages.SUCCESS
            )
        elif success_count == 0:
            # Total failure
            error_summary = "\n".join(error_messages[:5])  # Show first 5 errors
            if len(error_messages) > 5:
                error_summary += f"\n... and {len(error_messages) - 5} more errors"

            self.message_user(
                request,
                f"Failed to revert all {failed_count} log(s).\n\nErrors:\n{error_summary}",
                messages.ERROR
            )
        else:
            # Partial success
            error_summary = "\n".join(error_messages[:3])  # Show first 3 errors
            if len(error_messages) > 3:
                error_summary += f"\n... and {len(error_messages) - 3} more errors"

            self.message_user(
                request,
                f"Reverted {success_count} log(s). Failed: {failed_count}.\n\nErrors:\n{error_summary}",
                messages.WARNING
            )


@admin.register(BotAuditLog)
class BotAuditLogAdmin(admin.ModelAdmin):
    """Admin interface for BotAuditLog model (read-only)."""

    list_display = ['timestamp', 'user', 'event_type', 'command', 'habit', 'reward']
    list_filter = ['event_type', 'timestamp']
    search_fields = ['user__telegram_id', 'user__name', 'command', 'error_message']
    readonly_fields = ['timestamp', 'user', 'event_type', 'command', 'callback_data',
                       'habit', 'reward', 'habit_log', 'snapshot', 'error_message']
    ordering = ['-timestamp']
    date_hierarchy = 'timestamp'
    autocomplete_fields = []  # All fields are read-only

    fieldsets = (
        ('Event Information', {
            'fields': ('timestamp', 'user', 'event_type')
        }),
        ('Event Details', {
            'fields': ('command', 'callback_data', 'habit', 'reward', 'habit_log')
        }),
        ('Snapshot & Error', {
            'fields': ('snapshot', 'error_message'),
            'classes': ('collapse',)
        }),
    )

    def has_add_permission(self, request):
        """Disable add permission - logs are created automatically."""
        return False

    def has_change_permission(self, request, obj=None):
        """Allow viewing but not editing."""
        return False

    def has_delete_permission(self, request, obj=None):
        """Allow deletion for cleanup purposes."""
        return request.user.is_superuser


@admin.register(APIKey)
class APIKeyAdmin(admin.ModelAdmin):
    """Admin interface for APIKey model."""

    list_display = ['name', 'user', 'is_active', 'created_at', 'last_used_at', 'expires_at']
    list_filter = ['is_active', 'created_at', 'expires_at']
    search_fields = ['name', 'user__name', 'user__telegram_id']
    readonly_fields = ['id', 'key_hash', 'created_at', 'last_used_at']
    ordering = ['-created_at']
    autocomplete_fields = ['user']

    fieldsets = (
        ('Key Information', {
            'fields': ('id', 'user', 'name', 'key_hash')
        }),
        ('Status & Dates', {
            'fields': ('is_active', 'expires_at', 'created_at', 'last_used_at')
        }),
    )
