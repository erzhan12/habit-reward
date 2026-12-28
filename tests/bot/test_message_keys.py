"""Every bot message key used in src/ exists and is translated (issue #181).

`Messages.get` falls back to English for a missing translation and returns
`[Missing message: KEY]` for an unknown key, so a typo or a forgotten
translation only shows up when a user hits that screen. This test reads the
literal keys passed to `msg(...)` and `Messages.get(...)` in `src/` and checks
them against the English constants and the ru/kk translation tables.
"""

import ast
from pathlib import Path

from src.bot.messages import Messages

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
MESSAGES_MODULE = SRC / "bot" / "messages.py"
TRANSLATED_LANGUAGES = ("ru", "kk")


def _english_keys() -> set[str]:
    return {name for name in vars(Messages) if name.isupper() and not name.startswith("_")}


def _is_message_call(node: ast.Call) -> bool:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == "msg"
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "get"
        and isinstance(func.value, ast.Name)
        and func.value.id == "Messages"
    )


def _literal_key_uses() -> tuple[dict[str, list[str]], list[str]]:
    uses: dict[str, list[str]] = {}
    dynamic: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        if path == MESSAGES_MODULE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and _is_message_call(node) and node.args):
                continue
            location = f"{path.relative_to(ROOT)}:{node.lineno}"
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                uses.setdefault(first.value, []).append(location)
            else:
                dynamic.append(f"{location} {ast.unparse(first)}")
    return uses, dynamic


def test_literal_message_keys_exist_and_are_translated():
    uses, dynamic = _literal_key_uses()
    assert uses, "no msg()/Messages.get() calls found in src/; the scanner is broken"
    # A computed key cannot be checked statically; src/ has none today.
    assert not dynamic, f"non-literal message keys in src/: {dynamic}"

    english = _english_keys()
    problems = []
    for key, locations in sorted(uses.items()):
        missing = []
        if key not in english:
            missing.append("en")
        for lang in TRANSLATED_LANGUAGES:
            if key not in Messages._TRANSLATIONS.get(lang, {}):
                missing.append(lang)
        if missing:
            problems.append(f"{key!r} missing in {', '.join(missing)} (used at {', '.join(locations)})")
    assert not problems, "Bot message keys without a text:\n" + "\n".join(problems)


def test_translation_keys_have_an_english_constant():
    english = _english_keys()
    problems = []
    for lang in TRANSLATED_LANGUAGES:
        for key in sorted(set(Messages._TRANSLATIONS.get(lang, {})) - english):
            problems.append(f"{lang}: {key!r} ({key.encode('unicode_escape').decode()})")
    assert not problems, (
        "Translation keys that match no English Messages constant "
        "(typo, or a non-Latin look-alike letter?):\n" + "\n".join(problems)
    )
