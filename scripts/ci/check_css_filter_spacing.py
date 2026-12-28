#!/usr/bin/env python3
"""Fail if built CSS concatenates `filter:` functions without a space (issue #181).

The CSS minifier can drop the space between filter functions, turning
`filter: grayscale(1) opacity(0.5)` into `filter: grayscale(1)opacity(0.5)`,
which browsers reject, so the style silently disappears (PR #51). Run this
right after `npm run build` in `frontend/`.

Usage: python3 scripts/ci/check_css_filter_spacing.py [dist-dir]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIST = ROOT / "frontend" / "dist"

# A `filter:` declaration value, up to the end of the declaration.
FILTER_RE = re.compile(r"(?:^|[;{\s])-?(?:webkit-)?filter\s*:([^;}]*)")
# `)` immediately followed by a function name: `grayscale(1)opacity(0.5)`.
CONCAT_RE = re.compile(r"\)[A-Za-z]")


def main(argv: list[str]) -> int:
    dist = Path(argv[1]) if len(argv) > 1 else DEFAULT_DIST
    css_files = sorted(dist.rglob("*.css"))
    if not css_files:
        print(f"No CSS files found in {dist}; run `npm run build` first", file=sys.stderr)
        return 2

    problems = []
    for css in css_files:
        text = css.read_text(encoding="utf-8")
        for decl in FILTER_RE.finditer(text):
            value = decl.group(1)
            if CONCAT_RE.search(value):
                line = text.count("\n", 0, decl.start()) + 1
                problems.append(f"{css.relative_to(ROOT) if css.is_relative_to(ROOT) else css}:{line}: filter:{value.strip()}")

    print(f"Checked {len(css_files)} built CSS file(s) in {dist}")
    if problems:
        print("filter functions concatenated without a space:")
        print("\n".join(problems))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
