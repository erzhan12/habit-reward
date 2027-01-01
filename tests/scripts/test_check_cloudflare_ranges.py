"""Tests for scripts/check_cloudflare_ranges.py (issue #208)."""

import importlib.util
import io
import json
from pathlib import Path
from unittest.mock import patch

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_cloudflare_ranges.py"
spec = importlib.util.spec_from_file_location("check_cloudflare_ranges", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def _run(ranges: set[str]) -> int:
    payload = {
        "success": True,
        "result": {
            "ipv4_cidrs": [item for item in ranges if ":" not in item],
            "ipv6_cidrs": [item for item in ranges if ":" in item],
        },
    }
    response = io.BytesIO(json.dumps(payload).encode())
    with patch.object(check.urllib.request, "urlopen", return_value=response):
        return check.main()


def test_same_ranges_pass():
    assert _run(check.caddyfile_ranges(check.CADDYFILE.read_text())) == 0


def test_drift_fails_and_names_the_ranges(capsys):
    ranges = check.caddyfile_ranges(check.CADDYFILE.read_text())
    assert _run(ranges - {"104.16.0.0/13"} | {"192.0.2.0/24"}) == 1
    output = capsys.readouterr().out
    assert "Add: 192.0.2.0/24" in output
    assert "Remove: 104.16.0.0/13" in output


@pytest.mark.parametrize("payload", [{}, {"success": False}, {"success": True, "result": {}}])
def test_unexpected_response_is_an_error(payload):
    with pytest.raises(SystemExit):
        check.published_ranges(payload)


def test_missing_caddyfile_line_is_an_error():
    with pytest.raises(SystemExit):
        check.caddyfile_ranges("habitreward.org {\n}\n")


def test_network_failure_is_not_reported_as_drift():
    with patch.object(check.urllib.request, "urlopen", side_effect=TimeoutError("timed out")):
        with pytest.raises(SystemExit, match="could not fetch"):
            check.main()
