"""Checks for the request limit and deploy retry in the shared Caddyfile (YER-242)."""

from pathlib import Path

import pytest

CADDYFILE = Path(__file__).resolve().parents[2] / "deployment" / "caddy" / "Caddyfile"


def block(lines: list[str], opening: str) -> list[str]:
    """Return the stripped lines inside the only block that starts with `opening`.

    Assumes one directive or brace per line, as `caddy fmt` writes it.
    """
    assert lines.count(opening) == 1, f"expected exactly one {opening!r}"
    body: list[str] = []
    depth = 1
    for line in lines[lines.index(opening) + 1 :]:
        if line == "}":
            depth -= 1
            if depth == 0:
                return body
        elif line.endswith("{"):
            depth += 1
        body.append(line)
    raise AssertionError(f"{opening!r} is not closed")


@pytest.mark.parametrize(
    ("site", "upstream", "max_size"),
    [
        ("habitreward.org", "web:8000", "1000000"),
        ("lexi.habitreward.org", "host.docker.internal:8008", "1100000"),
    ],
)
def test_site_limits_body_and_retries_upstream(site: str, upstream: str, max_size: str) -> None:
    lines = [
        line.strip()
        for line in CADDYFILE.read_text().splitlines()
        if not line.strip().startswith("#")
    ]
    site_block = block(lines, f"{site} {{")

    assert block(site_block, "request_body {") == [f"max_size {max_size}"]

    proxy = block(site_block, f"reverse_proxy {upstream} {{")
    assert "lb_try_duration 30s" in proxy
    assert "lb_try_interval 1s" in proxy
    # An active check answers 503 until its next probe, which defeats the retry.
    assert not [line for line in proxy if line.startswith("health_")]
