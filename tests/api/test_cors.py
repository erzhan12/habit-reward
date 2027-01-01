"""Only listed origins get CORS headers from the API (issue #200)."""

import pytest
from fastapi.testclient import TestClient

from src.api import main

ALLOWED = "https://app.example"
OTHER = "https://evil.example"


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(main.api_settings, "api_cors_origins", ALLOWED)
    return TestClient(main.create_app())


def _preflight(api: TestClient, origin: str):
    return api.options(
        "/v1/habits",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )


def test_listed_origin_is_allowed_without_credentials(api: TestClient) -> None:
    for response in (api.get("/health", headers={"Origin": ALLOWED}), _preflight(api, ALLOWED)):
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == ALLOWED
        assert "access-control-allow-credentials" not in response.headers


def test_other_origin_gets_no_cors_headers(api: TestClient) -> None:
    assert "access-control-allow-origin" not in api.get("/health", headers={"Origin": OTHER}).headers
    preflight = _preflight(api, OTHER)
    assert preflight.status_code == 400
    assert "access-control-allow-origin" not in preflight.headers


def test_no_origin_is_allowed_when_the_list_is_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main.api_settings, "api_cors_origins", "")
    response = TestClient(main.create_app()).get("/health", headers={"Origin": OTHER})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers
