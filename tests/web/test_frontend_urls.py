"""Literal frontend URLs must resolve in Django's URLconf (issue #181).

A renamed or removed Django route leaves the Vue code calling the old path,
which only fails in the browser. This test collects the literal URLs passed to
``router.post/get/visit/...`` and ``fetch`` in ``frontend/src`` and resolves each
one with Django's URL resolver.
"""

import re
from pathlib import Path
from urllib.parse import urlsplit

from django.urls import Resolver404, resolve

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_SRC = ROOT / "frontend" / "src"
SOURCE_SUFFIXES = {".vue", ".js", ".ts"}
QUOTES = "'\"`"

CALL_RE = re.compile(r"\b(?:router\.(?:get|post|put|patch|delete|visit|replace)|fetch)\s*\(")
STRING_RE = re.compile(r"""(['"`])((?:\\.|(?!\1).)*)\1""")
TEMPLATE_EXPR_RE = re.compile(r"\$\{[^}]*\}")


def _call_arguments(text: str, open_paren: int) -> str:
    """Return the source between the opening parenthesis and its match."""
    depth = 0
    quote = None
    i = open_paren
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in QUOTES:
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                return text[open_paren + 1 : i]
        i += 1
    return text[open_paren + 1 :]


def _first_argument(args: str) -> str:
    depth = 0
    quote = None
    for i, ch in enumerate(args):
        if quote:
            if ch == quote and args[i - 1] != "\\":
                quote = None
        elif ch in QUOTES:
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            return args[:i]
    return args


def _frontend_urls() -> list[tuple[str, str]]:
    found = []
    for path in sorted(FRONTEND_SRC.rglob("*")):
        if path.suffix not in SOURCE_SUFFIXES or "__tests__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for call in CALL_RE.finditer(text):
            first = _first_argument(_call_arguments(text, call.end() - 1))
            for literal in STRING_RE.finditer(first):
                url = literal.group(2)
                if url.startswith("/"):
                    line = text.count("\n", 0, call.start()) + 1
                    found.append((f"{path.relative_to(ROOT)}:{line}", url))
    return found


def _to_request_path(url: str) -> str:
    # `${habitId}` -> `1`; a query built as `?${params.toString()}` is dropped.
    return urlsplit(TEMPLATE_EXPR_RE.sub("1", url)).path


def test_frontend_literal_urls_resolve():
    urls = _frontend_urls()
    assert len(urls) >= 5, f"too few frontend URLs found ({len(urls)}); the scanner is broken"

    missing = []
    for location, url in urls:
        try:
            resolve(_to_request_path(url))
        except Resolver404:
            missing.append(f"{location}: {url}")
    assert not missing, "Frontend URLs with no Django route:\n" + "\n".join(missing)


