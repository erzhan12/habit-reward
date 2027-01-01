#!/usr/bin/env python3
"""Compare the Cloudflare ranges in the Caddyfile with the published list (issue #208).

Caddy takes the visitor's address from Cf-Connecting-Ip only for peers in these
ranges. Visitors that come through a missing range share the address of a
Cloudflare server, which can break their login.

Usage: python3 scripts/check_cloudflare_ranges.py
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

API_URL = "https://api.cloudflare.com/client/v4/ips"
CADDYFILE = Path(__file__).resolve().parents[1] / "deployment" / "caddy" / "Caddyfile"


def caddyfile_ranges(text: str) -> set[str]:
    """Return the ranges of the ``@cloudflare`` matcher."""
    lines = re.findall(r"^\s*@cloudflare remote_ip (.+)$", text, re.MULTILINE)
    if len(lines) != 1:
        raise SystemExit(f"::error::expected one '@cloudflare remote_ip' line, found {len(lines)}")
    return set(lines[0].split())


def published_ranges(payload: dict) -> set[str]:
    """Return the ranges from the response of Cloudflare's API."""
    result = payload.get("result") or {}
    ipv4, ipv6 = result.get("ipv4_cidrs"), result.get("ipv6_cidrs")
    if not payload.get("success") or not ipv4 or not ipv6:
        raise SystemExit("::error::unexpected response from the Cloudflare API")
    return {*ipv4, *ipv6}


def main() -> int:
    """Print the differences; return 1 if there are any."""
    request = urllib.request.Request(API_URL, headers={"User-Agent": "cloudflare-range-check"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.load(response)
    except (OSError, ValueError) as error:
        raise SystemExit(f"::error::could not fetch Cloudflare's ranges: {error}") from error
    published = published_ranges(payload)
    configured = caddyfile_ranges(CADDYFILE.read_text())

    if published == configured:
        print(f"All {len(configured)} Cloudflare ranges match.")
        return 0
    print("::error::Update '@cloudflare remote_ip' in deployment/caddy/Caddyfile")
    print("Add:", " ".join(sorted(published - configured)) or "nothing")
    print("Remove:", " ".join(sorted(configured - published)) or "nothing")
    return 1


if __name__ == "__main__":
    sys.exit(main())
