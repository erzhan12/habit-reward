"""API notification step of the bot's habit edit flow, and the admin field (issue #184)."""

from unittest.mock import AsyncMock, Mock, patch

import pytest
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from telegram.ext import CallbackQueryHandler

from src.bot.handlers import habit_management_handler as h
from src.core.models import Habit, User

MODULE = "src.bot.handlers.habit_management_handler"


@pytest.fixture(autouse=True)
def _lang():
    with patch(f"{MODULE}.get_message_language_async", AsyncMock(return_value="en")):
        yield


@pytest.fixture
def update():
    update = Mock()
    update.effective_user.id = 42
    update.callback_query.answer = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.callback_query.message.reply_text = AsyncMock()
    update.message.reply_text = AsyncMock()
    return update


@pytest.fixture
def context():
    context = Mock()
    context.user_data = {
        "editing_habit_id": 7,
        "old_habit_name": "Run <5 km", "new_habit_name": "Run <5 km",
        "old_habit_weight": 1, "new_habit_weight": 1,
        "old_habit_grace_days": 0, "new_habit_grace_days": 0,
        "old_habit_exempt_days": [], "old_habit_api_notify": True,
    }
    return context


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["skip", "button", "typed"])
async def test_every_exempt_days_path_asks_about_notification(update, context, path):
    if path == "skip":
        state = await h.habit_edit_exempt_days_skip(update, context)
    elif path == "button":
        update.callback_query.data = "exempt_days_weekends"
        state = await h.habit_edit_exempt_days_selected(update, context)
    else:
        update.message.text = "2, 4"
        state = await h.habit_edit_exempt_days_text_received(update, context)

    assert state == h.AWAITING_EDIT_API_NOTIFY
    send = update.message.reply_text if path == "typed" else update.callback_query.edit_message_text
    assert "<b>On</b>" in send.await_args.args[0]  # current value


@pytest.mark.asyncio
@pytest.mark.parametrize("data, summary, saved", [
    ("api_notify_yes", "On → On", True),
    ("api_notify_no", "On → Off", False),
    ("skip_api_notify", "On → On", None),
])
async def test_answer_is_summarized_and_saved(update, context, data, summary, saved):
    context.user_data["new_habit_exempt_days"] = [2, 4]
    update.callback_query.data = data
    assert await h.habit_edit_api_notify_selected(update, context) == h.AWAITING_EDIT_CONFIRMATION
    text = update.callback_query.edit_message_text.await_args.args[0]
    assert summary in text
    assert "None → Tue, Thu" in text
    assert "Run &lt;5 km" in text

    update.callback_query.data = "confirm_yes"
    with (
        patch(f"{MODULE}.habit_service") as service,
        patch(f"{MODULE}.get_user_timezone", AsyncMock(return_value="UTC")),
        patch(f"{MODULE}.schedule_message_delete"),
    ):
        service.update_habit = AsyncMock(return_value=Mock())
        await h.habit_edit_confirmed(update, context)
    updates = service.update_habit.await_args.args[1]
    if saved is None:
        assert "notify_on_api_completion" not in updates
    else:
        assert updates["notify_on_api_completion"] is saved


@pytest.mark.parametrize("days, lang, label", [
    ([], "en", "None"), (None, "en", "None"), ([7, 6], "en", "Weekends (Sat/Sun)"),
    ([4, 2], "en", "Tue, Thu"), ([1, 7], "ru", "Пн, Вс"), ([1, 7], "kk", "Дс, Жк"),
    ([0, 3, 9], "en", "0, Wed, 9"),  # unvalidated values from a direct DB write
])
def test_exempt_days_label(days, lang, label):
    assert h._exempt_days_label(days, lang) == label


def test_step_buttons_reach_only_the_edit_flow():
    from src.bot.handlers.menu_handler import get_menu_handlers
    from src.bot.keyboards import build_api_notify_keyboard

    def matches(handlers, data):
        return [x for x in handlers if isinstance(x, CallbackQueryHandler) and x.pattern.match(data)]

    buttons = [b.callback_data for row in build_api_notify_keyboard().inline_keyboard for b in row]
    step = h.edit_habit_conversation.states[h.AWAITING_EDIT_API_NOTIFY]
    for data in buttons:
        assert len(matches(step, data)) == 1, data
        if data != "cancel_habit_flow":
            assert not matches(get_menu_handlers(), data), data


class HabitFlagStorageTests(TestCase):
    def setUp(self):
        admin = User.objects.create_superuser(username="a184", password=None, telegram_id="184", name="Admin")
        self.client.force_login(admin)
        self.habit = Habit.objects.create(user=admin, name="Walk")

    def test_editable_and_filterable_in_admin(self):
        self.assertFalse(self.habit.notify_on_api_completion)
        url = reverse("admin:core_habit_change", args=[self.habit.pk])
        form = {"user": self.habit.user_id, "name": "Walk", "weight": 0, "category": "", "active": "on",
                "notify_on_api_completion": "on"}
        self.assertEqual(self.client.post(url, form).status_code, 302)
        self.habit.refresh_from_db()
        self.assertTrue(self.habit.notify_on_api_completion)

        changelist = reverse("admin:core_habit_changelist")
        self.assertContains(self.client.get(changelist, {"notify_on_api_completion__exact": 1}), "Walk")
        self.assertNotContains(self.client.get(changelist, {"notify_on_api_completion__exact": 0}), ">Walk<")

    def test_database_default_covers_inserts_from_an_older_image(self):
        columns = [f.column for f in Habit._meta.concrete_fields
                   if f.column not in ("id", "notify_on_api_completion")]
        cols = ", ".join(columns)
        select = ", ".join("'Old image'" if c == "name" else c for c in columns)
        with connection.cursor() as cursor:
            cursor.execute(f"INSERT INTO habits ({cols}) SELECT {select} FROM habits WHERE id = %s", [self.habit.pk])
        self.assertFalse(Habit.objects.get(name="Old image").notify_on_api_completion)
