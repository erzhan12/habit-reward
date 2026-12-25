"""Unit tests for APIKeyService.verify_api_key against the real test database.

The API endpoint tests in tests/api/test_api_key_auth.py patch
api_key_service.verify_api_key, so these tests exercise the real verification
rules: prefix, lookup, revocation, expiry, inactive owner, and last_used_at.
"""

from datetime import datetime, timedelta, timezone

import pytest
from asgiref.sync import sync_to_async

from src.api.services.auth_code_service import APIKeyService
from src.core.models import APIKey, User

pytestmark = pytest.mark.asyncio


async def _make_user(telegram_id: str, *, is_active: bool = True) -> User:
    return await sync_to_async(User.objects.create_user)(
        username=f"tg_{telegram_id}",
        telegram_id=telegram_id,
        name="API key owner",
        is_active=is_active,
    )


async def _reload(api_key: APIKey) -> APIKey:
    return await sync_to_async(APIKey.objects.get)(pk=api_key.pk)


async def test_valid_key_returns_owner_and_marks_last_used():
    service = APIKeyService()
    owner = await _make_user("7000001")
    api_key, raw_key = await service.create_api_key(owner.id, "valid")
    assert api_key.last_used_at is None

    before = datetime.now(timezone.utc)
    result = await service.verify_api_key(raw_key)

    assert result is not None
    assert result.id == owner.id
    stored = await _reload(api_key)
    assert stored.last_used_at is not None
    assert stored.last_used_at >= before - timedelta(seconds=1)


async def test_key_without_prefix_is_rejected():
    service = APIKeyService()
    owner = await _make_user("7000001")
    api_key, raw_key = await service.create_api_key(owner.id, "prefix")
    without_prefix = raw_key.removeprefix("hrk_")

    assert await service.verify_api_key(without_prefix) is None
    assert (await _reload(api_key)).last_used_at is None


async def test_unknown_key_is_rejected():
    service = APIKeyService()
    owner = await _make_user("7000001")
    await service.create_api_key(owner.id, "known")

    assert await service.verify_api_key("hrk_this_key_was_never_issued") is None


async def test_empty_key_is_rejected():
    service = APIKeyService()
    assert await service.verify_api_key("") is None


async def test_revoked_key_is_rejected():
    service = APIKeyService()
    owner = await _make_user("7000001")
    api_key, raw_key = await service.create_api_key(owner.id, "revoked")
    assert await service.verify_api_key(raw_key) is not None

    revoked = await service.revoke_key(api_key.id, owner.id)
    assert revoked is not None

    assert await service.verify_api_key(raw_key) is None


async def test_expired_key_is_rejected():
    service = APIKeyService()
    owner = await _make_user("7000001")
    api_key, raw_key = await service.create_api_key(
        owner.id,
        "expired",
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )

    assert await service.verify_api_key(raw_key) is None
    assert (await _reload(api_key)).last_used_at is None


async def test_key_expiring_in_future_is_accepted():
    service = APIKeyService()
    owner = await _make_user("7000001")
    _, raw_key = await service.create_api_key(
        owner.id,
        "future-expiry",
        expires_at=datetime.now(timezone.utc) + timedelta(days=1),
    )

    result = await service.verify_api_key(raw_key)

    assert result is not None
    assert result.id == owner.id


async def test_key_of_inactive_user_is_rejected():
    service = APIKeyService()
    inactive = await _make_user("7000002", is_active=False)
    api_key, raw_key = await service.create_api_key(inactive.id, "inactive-owner")

    assert await service.verify_api_key(raw_key) is None
    assert (await _reload(api_key)).last_used_at is None


async def test_key_returns_its_own_owner_only():
    service = APIKeyService()
    owner = await _make_user("7000001")
    other = await _make_user("7000003")
    _, owner_key = await service.create_api_key(owner.id, "owner-key")
    _, other_key = await service.create_api_key(other.id, "other-key")

    owner_result = await service.verify_api_key(owner_key)
    other_result = await service.verify_api_key(other_key)

    assert owner_result is not None and owner_result.id == owner.id
    assert other_result is not None and other_result.id == other.id
