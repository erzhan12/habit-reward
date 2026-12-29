"""Telegram notice after a completion through the API (issue #184)."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.api.dependencies.auth import create_access_token
from src.core.models import Habit
from src.models.habit_completion_result import HabitCompletionResult
from src.services.transactions import ServiceBusyError


def _habit(pk, name, notify, user_id=1):
    habit = MagicMock(spec=Habit)
    habit.id, habit.user_id, habit.name = pk, user_id, name
    habit.notify_on_api_completion = notify
    return habit


def _result(habit_name):
    return HabitCompletionResult(
        habit_confirmed=True, habit_name=habit_name, streak_count=3, total_weight_applied=70.0
    )


@pytest.fixture
def habits():
    """Repository and service doubles; tests fill ``habits`` and may set ``fail``."""
    store = {"habits": {}, "fail": {}}

    async def complete(habit_name, **_):
        if habit_name in store["fail"]:
            raise store["fail"][habit_name]
        return _result(habit_name)

    with (
        patch("src.api.v1.routers.habits.habit_repository") as repo,
        patch("src.api.v1.routers.habits.habit_service") as service,
    ):
        repo.get_by_id = AsyncMock(side_effect=lambda pk: store["habits"].get(pk))
        service.process_habit_completion = AsyncMock(side_effect=complete)
        yield store


def _sent_text(telegram_send):
    telegram_send.assert_awaited_once()
    chat_id, texts = telegram_send.await_args.args
    assert chat_id == "123456789"
    assert len(texts) == 1
    return texts[0]


def test_flag_on_sends_full_result(client, habits, telegram_send):
    habits["habits"][1] = _habit(1, "Walk", True)
    assert client.post("/v1/habits/1/complete", json={}).status_code == 200
    text = _sent_text(telegram_send)
    assert "Marked through the API" in text
    assert "Walk" in text
    assert "🔥🔥🔥" in text
    assert "📅" not in text


def test_flag_off_sends_nothing(client, habits, telegram_send):
    habits["habits"][1] = _habit(1, "Walk", False)
    assert client.post("/v1/habits/1/complete", json={}).status_code == 200
    telegram_send.assert_not_awaited()


@pytest.mark.parametrize("error, status", [
    (ValueError("Habit 'Walk' already completed on 2026-12-29"), 409),
    (ServiceBusyError("busy"), 503),
])
def test_failed_completion_sends_nothing(client, habits, telegram_send, error, status):
    habits["habits"][1] = _habit(1, "Walk", True)
    habits["fail"]["Walk"] = error
    assert client.post("/v1/habits/1/complete", json={}).status_code == status
    telegram_send.assert_not_awaited()


def test_telegram_failure_keeps_success_response(client, habits, telegram_send):
    habits["habits"][1] = _habit(1, "Walk", True)
    telegram_send.side_effect = RuntimeError("network down")
    response = client.post("/v1/habits/1/complete", json={})
    assert response.status_code == 200
    assert response.json()["habit_name"] == "Walk"
    telegram_send.assert_awaited_once()


def test_past_day_includes_date_today_does_not(client, habits, telegram_send):
    habits["habits"][1] = _habit(1, "Walk", True)
    today = datetime.now(timezone.utc).date()
    past = today - timedelta(days=2)

    client.post("/v1/habits/1/complete", json={"target_date": past.isoformat()})
    assert past.strftime("%d %b %Y") in _sent_text(telegram_send)

    telegram_send.reset_mock()
    client.post("/v1/habits/1/complete", json={"target_date": today.isoformat()})
    assert "📅" not in _sent_text(telegram_send)


def test_batch_sends_one_message_for_flagged_successes(client, habits, telegram_send):
    habits["habits"] = {
        1: _habit(1, "Walk", True),
        2: _habit(2, "Read", True),
        3: _habit(3, "Silent", False),
        4: _habit(4, "Busy", True),
        5: _habit(5, "Foreign", True, user_id=99),
    }
    habits["fail"]["Busy"] = ServiceBusyError("busy")
    response = client.post(
        "/v1/habits/batch-complete",
        json={"completions": [{"habit_id": pk} for pk in (1, 2, 3, 4, 5, 6)]},
    )
    assert len(response.json()["results"]) == 3
    assert len(response.json()["errors"]) == 3
    text = _sent_text(telegram_send)
    assert "Walk" in text and "Read" in text
    assert not any(name in text for name in ("Silent", "Busy", "Foreign"))
    assert text.count("Marked through the API") == 1


def test_batch_telegram_failure_is_not_an_item_error(client, habits, telegram_send):
    habits["habits"][1] = _habit(1, "Walk", True)
    telegram_send.side_effect = RuntimeError("network down")
    data = client.post("/v1/habits/batch-complete", json={"completions": [{"habit_id": 1}]}).json()
    assert len(data["results"]) == 1
    assert data["errors"] == []


def test_api_key_and_jwt_both_notify(client_no_auth, habits, telegram_send, mock_user):
    habits["habits"][1] = _habit(1, "Walk", True)
    with patch("src.api.services.auth_code_service.api_key_service") as keys:
        keys.verify_api_key = AsyncMock(return_value=mock_user)
        response = client_no_auth.post("/v1/habits/1/complete", json={}, headers={"X-API-Key": "hrk_valid"})
    assert response.status_code == 200
    _sent_text(telegram_send)

    telegram_send.reset_mock()
    with patch("src.api.dependencies.auth.user_repository") as users:
        users.get_by_id = AsyncMock(return_value=mock_user)
        token = create_access_token(mock_user.id, mock_user.telegram_id)
        response = client_no_auth.post(
            "/v1/habits/1/complete", json={}, headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 200
    _sent_text(telegram_send)


@patch("src.api.v1.routers.habits.habit_repository")
def test_flag_in_create_update_and_response(repo, client, mock_habit):
    mock_habit.notify_on_api_completion = True
    repo.get_by_name = AsyncMock(return_value=None)
    repo.get_by_id = AsyncMock(return_value=mock_habit)
    repo.create = AsyncMock(return_value=mock_habit)
    repo.update = AsyncMock(return_value=mock_habit)

    created = client.post("/v1/habits", json={"name": "Walk", "notify_on_api_completion": True})
    assert repo.create.await_args.args[0]["notify_on_api_completion"] is True
    assert created.json()["notify_on_api_completion"] is True

    client.post("/v1/habits", json={"name": "Walk"})
    assert repo.create.await_args.args[0]["notify_on_api_completion"] is False

    client.patch("/v1/habits/1", json={"notify_on_api_completion": False})
    repo.update.assert_awaited_once_with(1, {"notify_on_api_completion": False})
