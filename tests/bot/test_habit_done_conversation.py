"""Routing of updates by the /habit_done conversation."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from telegram import Chat, Message, MessageEntity, Update, User

from src.bot.handlers.habit_done_handler import (
    AWAITING_HABIT_SELECTION,
    CONFIRMING_BACKDATE,
    SELECTING_BACKDATE_DATE,
    SELECTING_DATE_OPTION,
    habit_done_command,
    habit_done_conversation,
)

USER_ID = 999_000_111


def _message_update(text: str) -> Update:
    entities = (
        [MessageEntity(MessageEntity.BOT_COMMAND, 0, len(text))] if text.startswith("/") else []
    )
    message = Message(
        message_id=1,
        date=datetime.now(timezone.utc),
        chat=Chat(USER_ID, Chat.PRIVATE),
        from_user=User(USER_ID, "Test", is_bot=False),
        text=text,
        entities=entities,
    )
    message.set_bot(SimpleNamespace(username="test_bot"))
    return Update(update_id=1, message=message)


@pytest.fixture
def in_state():
    """Put the test user in a conversation state, and take them out afterwards."""
    key = (USER_ID, USER_ID)
    yield lambda state: habit_done_conversation._conversations.__setitem__(key, state)
    habit_done_conversation._conversations.pop(key, None)


def test_text_is_ignored_while_the_habit_list_is_shown(in_state) -> None:
    in_state(AWAITING_HABIT_SELECTION)
    assert habit_done_conversation.check_update(_message_update("went for a run")) is None


@pytest.mark.parametrize(
    "state",
    [
        AWAITING_HABIT_SELECTION,
        SELECTING_DATE_OPTION,
        SELECTING_BACKDATE_DATE,
        CONFIRMING_BACKDATE,
    ],
)
def test_habit_done_restarts_an_open_conversation(in_state, state: int) -> None:
    in_state(state)
    result = habit_done_conversation.check_update(_message_update("/habit_done"))
    assert result is not None, "/habit_done got no answer while a conversation was open"
    assert result[2].callback is habit_done_command
