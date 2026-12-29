"""Django ORM models for habit reward system."""

import re

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


def validate_iana_timezone(value: str) -> None:
    """Validate that value is a valid IANA timezone name."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    try:
        ZoneInfo(value)
    except (KeyError, ZoneInfoNotFoundError, ValueError) as e:
        raise ValidationError(
            f"'{value}' is not a valid IANA timezone: {e}"
        ) from e


class User(AbstractUser):
    """User account and profile extending Django's AbstractUser.

    Inherits from AbstractUser to enable Django authentication features
    while maintaining Telegram bot compatibility.

    Inherited fields from AbstractUser:
    - username: CharField (unique, required) - Auto-generated as f"tg_{telegram_id}"
    - email: EmailField (optional)
    - password: CharField (hashed password, unusable for Telegram-only users)
    - first_name, last_name: CharField (optional)
    - is_staff: BooleanField (Django admin access)
    - is_superuser: BooleanField (Django superuser permissions)
    - is_active: BooleanField (replaces custom 'active' field)
    - date_joined: DateTimeField (replaces 'created_at')
    """

    # Custom Telegram-specific fields
    telegram_id = models.CharField(
        max_length=50,
        unique=True,
        db_index=True,
        help_text="Unique Telegram user ID"
    )
    name = models.CharField(
        max_length=255,
        help_text="User display name (separate from first_name/last_name)"
    )
    language = models.CharField(
        max_length=2,
        default='en',
        choices=[
            ('en', 'English'),
            ('ru', 'Russian'),
            ('kk', 'Kazakh'),
        ],
        help_text="User's preferred language (ISO 639-1 code)"
    )
    timezone = models.CharField(
        max_length=50,
        default='UTC',
        validators=[validate_iana_timezone],
        help_text="User's IANA timezone (e.g. Asia/Almaty, Europe/Moscow)"
    )
    THEME_CHOICES = [
        ('clean_modern', 'Clean Modern'),
        ('gamified_arcade', 'Gamified Arcade'),
        ('cozy_warm', 'Cozy Warm'),
        ('minimalist_zen', 'Minimalist Zen'),
        ('ios_native', 'iOS Native'),
        ('dark_focus', 'Dark Focus'),
        ('retro_terminal', 'Retro Terminal'),
        ('nature_forest', 'Nature Forest'),
        ('night_arcade', 'Night Arcade'),
        ('ticket_stub', 'Ticket Stub'),
        ('quest_log', 'Quest Log'),
    ]
    VALID_THEMES = {choice[0] for choice in THEME_CHOICES}

    theme = models.CharField(
        max_length=20,
        choices=THEME_CHOICES,
        default='clean_modern',
        help_text="User's selected UI theme"
    )
    no_reward_probability = models.FloatField(
        default=50.0,
        validators=[MinValueValidator(0.01), MaxValueValidator(99.99)],
        help_text="Legacy setting, unused since feature 0048: the reward chance depends only on the streak"
    )
    telegram_username = models.CharField(
        max_length=32,
        null=True,
        blank=True,
        unique=True,
        db_index=True,
        help_text="Telegram @username (lowercase, without @)"
    )
    last_bot_message_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="ID of the last bot message (for editing from REST API)"
    )
    updated_at = models.DateTimeField(auto_now=True)

    # Django's is_active field (from AbstractUser) replaces custom 'active' field
    # Default is True in AbstractUser, we'll override in Meta

    class Meta:
        db_table = 'users'
        indexes = [
            models.Index(fields=['telegram_id']),
            models.Index(fields=['is_active']),
            models.Index(fields=['telegram_username']),
        ]
        constraints = [
            # DB-level enforcement: save() validation is bypassed by
            # bulk_create/bulk_update/QuerySet.update(), so this constraint
            # ensures telegram_username is always lowercase alnum/underscore
            # 3-32 chars when set (NULL is allowed).
            #
            # NOTE: This uses PostgreSQL regex syntax (__regex lookup).
            # SQLite supports a subset of regex via a Python callback, but
            # behavior may differ from PostgreSQL (e.g. locale handling).
            # See check_sqlite_username_constraint() in src/web/checks.py.
            models.CheckConstraint(
                condition=(
                    models.Q(telegram_username__isnull=True)
                    | models.Q(telegram_username__regex=r'^[a-z0-9_]{3,32}$')
                ),
                name='user_telegram_username_format',
            ),
        ]
        ordering = ['-date_joined']

    def __str__(self):
        return f"{self.name} ({self.telegram_id})"

    def save(self, *args, **kwargs):
        """Override save to auto-generate username from telegram_id if not set.

        LIMITATION: This validation only runs on individual ``save()`` calls.
        It is bypassed by ``bulk_create()``, ``bulk_update()``, and
        ``QuerySet.update()`` which skip the model's ``save()`` method
        entirely.  The database-level CHECK constraint on
        ``telegram_username`` (see Meta.constraints) provides a safety net
        for those code paths.
        """
        if not self.username and self.telegram_id:
            self.username = f"tg_{self.telegram_id}"

        # Validate telegram_username format instead of silently normalizing,
        # to prevent collisions (e.g. "User_1" and "user1" mapping to same value).
        if self.telegram_username:
            cleaned = self.telegram_username.lstrip('@').lower()
            if not re.match(r'^[a-z0-9_]{3,32}$', cleaned):
                raise ValidationError(
                    f"Invalid telegram_username '{self.telegram_username}': "
                    "must be 3-32 lowercase alphanumeric characters or underscores."
                )
            self.telegram_username = cleaned

        # Set unusable password for Telegram-only users if no password set
        if not self.password:
            self.set_unusable_password()

        super().save(*args, **kwargs)


class Habit(models.Model):
    """Habit definition."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='habits',
        help_text="User who owns this habit"
    )
    name = models.CharField(
        max_length=255,
        help_text="Habit name"
    )
    weight = models.IntegerField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(30)],
        help_text="Habit weight (0-30). Counts toward daily points only; does not affect the reward chance since feature 0048"
    )
    category = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        help_text="Habit category (e.g., health, productivity)"
    )
    allowed_skip_days = models.IntegerField(
        default=0,
        validators=[MinValueValidator(0)],
        help_text="Number of consecutive days user can skip without breaking streak (0 for strict)"
    )
    exempt_weekdays = models.JSONField(
        default=list,
        blank=True,
        help_text="List of weekday numbers (1=Mon, 7=Sun) that don't count against streak"
    )
    streak_epoch = models.DateField(
        null=True,
        blank=True,
        help_text="User-local date from which completions count toward the streak "
        "(feature 0048 launch reset). Earlier logs are ignored as predecessors; a log "
        "on this date counts as streak day 1. Null: all history counts."
    )
    freeze_count = models.PositiveSmallIntegerField(
        default=0,
        help_text="Unused streak freezes held by this habit (0 or 1). Changed only through "
        "FreezeService / admin actions, never by a form save (feature 0048)."
    )
    notify_on_api_completion = models.BooleanField(
        default=False,
        # Database default too: an image rolled back past this migration must
        # still be able to insert habits (issue #184).
        db_default=False,
        help_text="Send a Telegram message when this habit is completed through the REST API"
    )
    active = models.BooleanField(
        default=True,
        help_text="Whether habit is active"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'habits'
        unique_together = [('user', 'name')]
        indexes = [
            models.Index(fields=['user', 'active', 'name']),
            models.Index(fields=['category']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(freeze_count__gte=0, freeze_count__lte=1),
                name='habit_freeze_count_range',
            ),
        ]
        ordering = ['name']

    def __str__(self):
        if self.user:
            return f"{self.user.name} - {self.name}"
        return self.name


class Reward(models.Model):
    """Reward definition."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='rewards',
        help_text="User who owns this reward"
    )
    name = models.CharField(
        max_length=255,
        help_text="Reward name"
    )
    weight = models.FloatField(
        default=1.0,
        help_text="Reward weight for selection probability"
    )
    pieces_required = models.IntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        help_text="Number of pieces needed (1 for instant rewards)"
    )
    piece_value = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Value of each piece earned"
    )
    max_daily_claims = models.IntegerField(
        null=True,
        blank=True,
        help_text="Maximum times this reward can be claimed per day (NULL or 0 = unlimited)"
    )
    is_recurring = models.BooleanField(
        default=True,
        help_text="If True, reward can be claimed multiple times. If False, reward auto-deactivates after first claim."
    )
    active = models.BooleanField(default=True, help_text="Whether reward is active")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'rewards'
        unique_together = [('user', 'name')]
        indexes = [
            models.Index(fields=['user', 'active']),
        ]
        ordering = ['name']

    def __str__(self):
        if self.user:
            return f"{self.user.name} - {self.name}"
        return self.name


class RewardProgress(models.Model):
    """User progress toward a reward."""

    class RewardStatus(models.TextChoices):
        """Status of reward progress."""
        PENDING = '🕒 Pending', 'Pending'
        ACHIEVED = '⏳ Achieved', 'Achieved'
        CLAIMED = '✅ Claimed', 'Claimed'

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='reward_progress',
        help_text="Link to user"
    )
    reward = models.ForeignKey(
        Reward,
        on_delete=models.CASCADE,
        related_name='user_progress',
        help_text="Link to reward"
    )
    pieces_earned = models.IntegerField(
        default=0,
        help_text="Number of pieces earned so far"
    )
    claimed = models.BooleanField(
        default=False,
        help_text="Whether user has claimed this reward"
    )
    times_claimed = models.PositiveIntegerField(
        default=0,
        help_text="Number of times this reward has been claimed"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'reward_progress'
        unique_together = [('user', 'reward')]
        indexes = [
            models.Index(fields=['user', 'reward']),
            models.Index(fields=['user']),
            models.Index(fields=['user', 'claimed']),
            models.Index(fields=['user', 'times_claimed']),
        ]
        ordering = ['reward__name']

    def get_status(self):
        """Computed status (replaces Airtable formula).

        IMPORTANT: This method requires the reward relationship to be loaded
        via select_related('reward') to avoid synchronous DB queries in async contexts.
        """
        if self.claimed:
            return self.RewardStatus.CLAIMED

        # Get pieces_required safely to avoid sync DB queries in async contexts
        pieces_required = self._get_pieces_required_safe()

        if self.pieces_earned >= pieces_required:
            return self.RewardStatus.ACHIEVED
        else:
            return self.RewardStatus.PENDING

    def _get_pieces_required_safe(self):
        """Safely get pieces_required without triggering sync DB queries.

        Returns:
            int: pieces_required value

        Raises:
            ValueError: If reward is not loaded and no cached value exists
        """
        # Check if we have a cached value (set by repository methods)
        if hasattr(self, '_cached_pieces_required'):
            return self._cached_pieces_required

        # Check if reward is loaded in Django's cache
        if hasattr(self, '_state') and 'reward' in self._state.fields_cache:
            return self.reward.pieces_required

        # Fallback: try to access reward (will fail in async context)
        # This maintains backward compatibility but with better error message
        try:
            return self.reward.pieces_required
        except Exception as e:
            raise ValueError(
                "RewardProgress.get_status() requires reward to be prefetched with "
                "select_related('reward'), or _cached_pieces_required to be set. "
                f"Original error: {e}"
            ) from e

    def get_pieces_required(self):
        """Get pieces required from linked reward (replaces Airtable lookup).

        IMPORTANT: Only access this after using select_related('reward')
        to avoid synchronous database queries in async code.
        """
        return self.reward.pieces_required

    def get_progress_percent(self):
        """Calculate progress percentage."""
        pieces_required = self.get_pieces_required()
        if not pieces_required or pieces_required == 0:
            return 0.0
        return min((self.pieces_earned / pieces_required) * 100, 100.0)

    def get_status_emoji(self):
        """Get emoji for current status."""
        return self.get_status().value.split()[0]

    def __str__(self):
        return f"{self.user.name} - {self.reward.name} ({self.pieces_earned}/{self.get_pieces_required()})"


class HabitLog(models.Model):
    """Habit completion log entry."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='habit_logs',
        help_text="Link to user"
    )
    habit = models.ForeignKey(
        Habit,
        on_delete=models.CASCADE,
        related_name='logs',
        help_text="Link to habit"
    )
    reward = models.ForeignKey(
        Reward,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='awarded_in_logs',
        help_text="Link to reward (if awarded)"
    )
    timestamp = models.DateTimeField(
        auto_now_add=True,
        help_text="When habit was completed"
    )
    got_reward = models.BooleanField(
        default=False,
        help_text="Whether a meaningful reward was given"
    )
    streak_count = models.IntegerField(
        default=1,
        help_text="Current streak for this habit"
    )
    habit_weight = models.IntegerField(
        help_text="Habit weight at time of completion (0-30)"
    )
    # ⚠️ BREAKING CHANGE (migration 0026, 2026-02)
    # ─────────────────────────────────────────────
    # SEMANTIC CHANGE: Before migration 0026, this field stored the total weight
    # multiplier (e.g. 1.5, 11.0) from the old formula:
    #   total_weight = habit_weight × (1 + streak × STREAK_MULTIPLIER_RATE)
    # After migration 0026, this field stores the effective no-reward probability %
    # (e.g. 40.0 means 40% chance of no reward) from the new formula:
    #   effective_no_reward = max(base - habit_weight - (streak × STREAK_REDUCTION_RATE), MIN)
    # Since feature 0048 it is 100 - reward_chance(streak) (streak only; fractional).
    # Old records retain legacy multiplier values. Query by date to distinguish.
    total_weight_applied = models.FloatField(
        help_text="Effective no-reward probability % applied during reward selection "
        "(100 - reward chance since feature 0048; pre-0026 records contain legacy "
        "multiplier values)"
    )
    last_completed_date = models.DateField(
        help_text="Date of completion (for streak tracking)"
    )

    class Meta:
        db_table = 'habit_logs'
        indexes = [
            models.Index(fields=['user', 'habit', '-timestamp']),
            models.Index(fields=['user', '-timestamp']),
            models.Index(fields=['last_completed_date']),
            models.Index(fields=['got_reward']),
            models.Index(fields=['user', 'last_completed_date']),
            models.Index(fields=['user', 'habit', 'last_completed_date']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['habit', 'last_completed_date'],
                name='uniq_habitlog_habit_day',
            ),
        ]
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.user.name} - {self.habit.name} ({self.timestamp.date()})"


class HabitFreezeEvent(models.Model):
    """A streak freeze won (EARNED) or spent (SPENT) by a habit (feature 0048).

    Provenance invariant: ``habit.freeze_count == 1`` iff an EARNED event with
    ``state='held'`` exists or an untracked (admin-granted) freeze is held, and at
    most one EARNED event per habit is ``held``.
    """

    class EventType(models.TextChoices):
        EARNED = 'earned', 'Earned'
        SPENT = 'spent', 'Spent'

    class State(models.TextChoices):
        HELD = 'held', 'Held'
        SPENT = 'spent', 'Spent'
        FORFEITED = 'forfeited', 'Forfeited'

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='freeze_events',
        help_text="Owner, for per-user queries",
    )
    habit = models.ForeignKey(
        Habit, on_delete=models.CASCADE, related_name='freeze_events',
    )
    habit_log = models.ForeignKey(
        HabitLog, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='freeze_events',
        help_text="EARNED: the completion that won the freeze (null for non-completion "
        "grants or after that completion was undone). SPENT: always null",
    )
    event_type = models.CharField(max_length=10, choices=EventType.choices)
    earned_on = models.DateField(
        null=True, blank=True,
        help_text="EARNED: user-local date of the winning completion; null otherwise",
    )
    covered_date = models.DateField(
        null=True, blank=True,
        help_text="SPENT: user-local date of the missed day the freeze covered",
    )
    state = models.CharField(
        max_length=10, choices=State.choices, null=True, blank=True,
        help_text="EARNED only: held (in inventory), spent, or forfeited (returned "
        "while another freeze was held)",
    )
    earned_event = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='spends',
        help_text="SPENT only: the EARNED event whose freeze this spend consumed "
        "(null for an untracked freeze)",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'habit_freeze_events'
        indexes = [
            models.Index(fields=['habit', 'event_type', 'state']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(event_type='spent', covered_date__isnull=False,
                             earned_on__isnull=True, state__isnull=True)
                    | models.Q(event_type='earned', covered_date__isnull=True,
                               state__isnull=False, earned_event__isnull=True)
                ),
                name='freeze_event_shape',
            ),
            models.CheckConstraint(
                condition=~models.Q(event_type='spent') | models.Q(habit_log__isnull=True),
                name='freeze_spent_has_no_log',
            ),
            models.UniqueConstraint(
                fields=['habit', 'covered_date'],
                condition=models.Q(event_type='spent'),
                name='uniq_freeze_spent_habit_day',
            ),
            models.UniqueConstraint(
                fields=['habit_log', 'event_type'],
                condition=models.Q(habit_log__isnull=False),
                name='uniq_freeze_event_log_type',
            ),
            models.UniqueConstraint(
                fields=['habit'],
                condition=models.Q(event_type='earned', state='held'),
                name='uniq_freeze_held_per_habit',
            ),
        ]
        ordering = ['created_at']

    def __str__(self):
        when = self.covered_date if self.event_type == 'spent' else self.earned_on
        return f"{self.habit_id} {self.event_type} {when or ''}".strip()


class BotAuditLog(models.Model):
    """Audit log for high-level Telegram bot interactions.

    Captures event snapshots for debugging data corruption issues and user support.
    Logs are retained for 90 days with automatic cleanup.
    """

    class EventType(models.TextChoices):
        """Types of events logged in the audit trail."""
        COMMAND = 'command', 'Command'
        HABIT_COMPLETED = 'habit_completed', 'Habit Completed'
        HABIT_REVERTED = 'habit_reverted', 'Habit Reverted'
        REWARD_SELECTED = 'reward_selected', 'Reward Selected'
        REWARD_CLAIMED = 'reward_claimed', 'Reward Claimed'
        REWARD_REVERTED = 'reward_reverted', 'Reward Reverted'
        BUTTON_CLICK = 'button_click', 'Button Click'
        ERROR = 'error', 'Error'

    timestamp = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
        help_text="When the event occurred"
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='audit_logs',
        db_index=True,
        help_text="User who triggered the event"
    )
    event_type = models.CharField(
        max_length=20,
        choices=EventType.choices,
        db_index=True,
        help_text="Type of event"
    )
    command = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        help_text="Command name (e.g., /habit_done, /streaks)"
    )
    callback_data = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text="Button callback data from inline keyboards"
    )
    habit = models.ForeignKey(
        Habit,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs',
        help_text="Related habit (if applicable)"
    )
    reward = models.ForeignKey(
        Reward,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs',
        help_text="Related reward (if applicable)"
    )
    habit_log = models.ForeignKey(
        HabitLog,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs',
        help_text="Related habit log entry (if applicable)"
    )
    snapshot = models.JSONField(
        null=True,
        blank=True,
        help_text="State snapshot at time of event (JSON)"
    )
    error_message = models.TextField(
        null=True,
        blank=True,
        help_text="Error message and traceback (for ERROR events)"
    )

    class Meta:
        db_table = 'bot_audit_logs'
        indexes = [
            models.Index(fields=['user', '-timestamp']),
            models.Index(fields=['event_type', '-timestamp']),
        ]
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.user.name} - {self.event_type} ({self.timestamp})"


class AuthCode(models.Model):
    """One-time authentication code for secure API login.

    Users request a code via the API, receive it in Telegram,
    then enter it in the web/mobile app to prove Telegram ownership.
    """

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='auth_codes',
        help_text="User this code belongs to"
    )
    code = models.CharField(
        max_length=6,
        help_text="6-digit numeric code"
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text="When the code was generated"
    )
    expires_at = models.DateTimeField(
        help_text="When the code expires (5 minutes from creation)"
    )
    used = models.BooleanField(
        default=False,
        help_text="Whether the code has been used"
    )
    device_info = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text="Device/browser info from the requesting app"
    )
    telegram_message_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Telegram message ID of the code message (for deletion)"
    )
    failed_attempts = models.IntegerField(
        default=0,
        help_text="Number of failed verification attempts"
    )
    locked_until = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Time until which this code is locked due to too many failures"
    )

    class Meta:
        db_table = 'auth_codes'
        indexes = [
            models.Index(fields=['user', 'code']),
            models.Index(fields=['expires_at']),
        ]
        ordering = ['-created_at']

    def __str__(self):
        return f"AuthCode for {self.user.name} (expires: {self.expires_at})"


class WebLoginRequest(models.Model):
    """Bot-based web login request.

    User enters @username on web, bot sends Confirm/Deny buttons,
    web polls for the result.
    """

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        CONFIRMED = 'confirmed', 'Confirmed'
        DENIED = 'denied', 'Denied'
        USED = 'used', 'Used'

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='web_login_requests',
        help_text="User this login request belongs to"
    )
    token = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        help_text="Random token for polling status"
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
        help_text="Current status of the login request"
    )
    device_info = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text="Browser/device info from the requesting client"
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text="When the request was created"
    )
    expires_at = models.DateTimeField(
        help_text="When the request expires (5 minutes from creation)"
    )
    telegram_message_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Telegram message ID of the Confirm/Deny message"
    )

    class Meta:
        db_table = 'web_login_requests'
        indexes = [
            models.Index(fields=['token']),
            models.Index(fields=['user', 'status']),
            models.Index(fields=['expires_at']),
            models.Index(fields=['token', 'status'], name='web_login_r_token_status_idx'),
            models.Index(
                fields=['token', 'status', 'expires_at'],
                name='wlr_status_check_idx',
            ),
            # Composite index for the invalidation query in
            # _create_login_request_with_retry (filters on user + status + expires_at).
            models.Index(
                fields=['user', 'status', 'expires_at'],
                name='wlr_user_status_expires_idx',
            ),
            # Composite index for queries filtering by user + expires_at
            # (e.g. displaying a user's active login requests).
            models.Index(
                fields=['user', 'expires_at'],
                name='wlr_user_expires_idx',
            ),
            # Standalone index for queries filtering only by user
            # (composite indexes above all pair user with other fields).
            models.Index(fields=['user'], name='wlr_user_idx'),
        ]
        ordering = ['-created_at']

    def __str__(self):
        return f"WebLoginRequest for {self.user.name} ({self.status})"


class LoginTokenIpBinding(models.Model):
    """Binds a login token to the originating IP address.

    Database-backed storage replaces session-based IP binding to prevent
    session fixation, CSRF, and cookie exposure attacks.  Each row ties
    a login token to the IP that created it; status polling and login
    completion endpoints verify the caller's IP against this record.
    """

    token = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        help_text="Login token (matches WebLoginRequest.token)"
    )
    ip_address = models.CharField(
        max_length=45,
        help_text="IPv4 or IPv6 address that created the token"
    )
    expires_at = models.DateTimeField(
        help_text="When this binding expires (same as the login request)"
    )

    class Meta:
        db_table = 'login_token_ip_bindings'
        indexes = [
            models.Index(fields=['expires_at'], name='ltib_expires_idx'),
        ]

    def __str__(self):
        return f"IPBinding {self.token[:8]}… → {self.ip_address}"


class APIKey(models.Model):
    """API key for automated integrations.

    Users create keys via Telegram bot for use in fitness apps,
    iOS Shortcuts, scripts, etc. Keys are shown once and stored as hashes.
    """

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='api_keys',
        help_text="User who owns this API key"
    )
    key_hash = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        help_text="SHA256 hash of the API key (never store plaintext)"
    )
    name = models.CharField(
        max_length=100,
        help_text="User-friendly name (e.g., 'Fitness App', 'iOS Shortcut')"
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text="When the key was created"
    )
    last_used_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the key was last used"
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Whether the key is active (can be revoked)"
    )
    expires_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Optional expiration date"
    )

    class Meta:
        db_table = 'api_keys'
        indexes = [
            models.Index(fields=['user', 'is_active']),
            models.Index(fields=['key_hash']),
        ]
        ordering = ['-created_at']

    def __str__(self):
        return f"APIKey '{self.name}' for {self.user.name}"


class TelegramMessageDeletion(models.Model):
    """A bot message to delete later (issue #187); the row goes away with the message."""

    chat_id = models.CharField(max_length=50, help_text="Telegram chat ID")
    message_id = models.BigIntegerField(help_text="Telegram message ID")
    delete_after = models.DateTimeField(db_index=True, help_text="When to delete the message")
    expires_at = models.DateTimeField(
        help_text="Telegram refuses deletion after this time, so stop trying"
    )

    class Meta:
        db_table = 'telegram_message_deletions'
        ordering = ['delete_after']

    def __str__(self):
        return f"Message {self.message_id} in chat {self.chat_id}"
