"""Client IP behind Caddy: each visitor needs their own rate-limit bucket (#169, #203).

The app is wrapped by uvicorn exactly as in production, with the trusted proxy
ranges read from docker-compose.yml, and called from Caddy's container address.
"""

import asyncio
import re
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import uvicorn
from django.core.cache import cache

from src.realtime.websocket import _get_client_ip

DEPLOYMENT = Path(__file__).parents[1] / "deployment"
COMPOSE_FILE = DEPLOYMENT / "docker/docker-compose.yml"
CADDYFILE = DEPLOYMENT / "caddy/Caddyfile"
# Address the production app logged for requests that came through Caddy.
CADDY = "172.18.0.3"
VISITOR_A = "203.0.113.10"
VISITOR_B = "198.51.100.20"
STATUS_LIMIT = 30  # AUTH_STATUS_RATE_LIMIT default


@pytest.fixture
def behind_uvicorn(monkeypatch):
    """Return a function that wraps an ASGI app in uvicorn's production middleware."""
    match = re.search(r'^\s*FORWARDED_ALLOW_IPS: "?([^"\n]+)"?$', COMPOSE_FILE.read_text(), re.M)
    if match:
        monkeypatch.setenv("FORWARDED_ALLOW_IPS", match[1])
    else:
        monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)

    def wrap(app):
        config = uvicorn.Config(app, log_config=None)
        config.load()
        return config.loaded_app

    return wrap


def _seen_client(wrap, peer: str, forwarded_for: str | None, scope_type: str = "http") -> str:
    """Return the client IP the app sees for a request from *peer*."""
    seen = []

    async def app(scope, receive, send):
        seen.append(scope)

    headers = [(b"x-forwarded-for", forwarded_for.encode())] if forwarded_for else []
    scope = {
        "type": scope_type,
        "asgi": {"version": "3.0"},
        "scheme": "ws" if scope_type == "websocket" else "http",
        "path": "/",
        "client": (peer, 40000),
        "headers": headers,
    }
    asyncio.run(wrap(app)(scope, None, None))
    return seen[0]["client"][0]


@pytest.mark.parametrize("scope_type", ["http", "websocket"])
@pytest.mark.parametrize("visitor", [VISITOR_A, "2001:db8::1"])
def test_visitor_address_comes_from_caddy(behind_uvicorn, scope_type, visitor):
    assert _seen_client(behind_uvicorn, CADDY, visitor, scope_type) == visitor


def test_header_from_untrusted_peer_is_ignored(behind_uvicorn):
    assert _seen_client(behind_uvicorn, VISITOR_A, VISITOR_B) == VISITOR_A


def test_forged_entry_before_the_real_address_is_ignored(behind_uvicorn):
    """Caddy replaces the header; if a proxy ever appends, only its entry counts."""
    assert _seen_client(behind_uvicorn, CADDY, f"1.1.1.1, {VISITOR_A}") == VISITOR_A


def test_websocket_limiter_uses_visitor_address(behind_uvicorn):
    from starlette.websockets import WebSocket

    seen = []

    async def app(scope, receive, send):
        seen.append(_get_client_ip(WebSocket(scope, receive, send)))

    async def connect(visitor):
        scope = {
            "type": "websocket",
            "asgi": {"version": "3.0"},
            "scheme": "ws",
            "path": "/ws/updates/",
            "client": (CADDY, 40000),
            "headers": [(b"x-forwarded-for", visitor.encode())],
        }
        await behind_uvicorn(app)(scope, None, None)

    asyncio.run(connect(VISITOR_A))
    asyncio.run(connect(VISITOR_B))
    assert seen == [VISITOR_A, VISITOR_B]


@pytest.mark.django_db
def test_one_visitor_cannot_use_up_the_login_limit_of_another(behind_uvicorn):
    from asgi import app

    cache.clear()
    transport = httpx.ASGITransport(app=behind_uvicorn(app), client=(CADDY, 40000))

    async def scenario():
        async with httpx.AsyncClient(transport=transport, base_url="https://testserver") as client:

            async def poll(visitor, number):
                # A malformed token is rejected after the limiter and before the
                # database; a new one each time avoids the per-token limit.
                response = await client.get(
                    f"/auth/bot-login/status/bad{number}/",
                    headers={"X-Forwarded-For": visitor, "X-Forwarded-Proto": "https"},
                )
                return response.status_code

            first = [await poll(VISITOR_A, number) for number in range(STATUS_LIMIT + 1)]
            return first, await poll(VISITOR_B, 100)

    # Fixed time: django-ratelimit windows are aligned to the clock.
    with patch("django_ratelimit.core.time.time", return_value=1_700_000_000.0):
        first_visitor, second_visitor = asyncio.run(scenario())
    cache.clear()

    assert 429 not in first_visitor[:STATUS_LIMIT]
    assert first_visitor[STATUS_LIMIT] == 429
    assert second_visitor != 429


def test_caddy_sends_the_visitor_address_and_not_the_one_of_cloudflare():
    """Cloudflare's servers change between requests, which would break the IP binding."""
    site = re.search(r"^habitreward\.org \{\n(.*?)^\}", CADDYFILE.read_text(), re.M | re.S)[1]

    assert re.search(r"^ +@cloudflare remote_ip (\S+/\d+ ?){22}$", site, re.M)
    assert "vars visitor_ip {remote_host}\n" in site
    assert "vars @cloudflare visitor_ip {header.Cf-Connecting-Ip}\n" in site
    assert "header_up X-Forwarded-For {vars.visitor_ip}\n" in site
