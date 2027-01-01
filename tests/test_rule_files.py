"""The rule files in `.claude/rules/` are indexed and their path filters match files (#201).

A `paths:` pattern that matches nothing makes Claude Code skip the rule silently.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RULE_FILES = sorted((ROOT / ".claude" / "rules").glob("*.md"))
ALWAYS_LOADED = {"code-style.md", "project.md", "workflows.md"}
FRONT_MATTER_RE = re.compile(r'\A---\npaths:\n((?:  - "[^"\n]+"\n)+)---\n')


def _tracked_files() -> list[Path]:
    output = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout
    return [Path(name) for name in output.split("\0") if name]


@pytest.mark.parametrize("index", ["RULES.md", "AGENTS.md"])
def test_every_rule_file_is_indexed(index):
    text = (ROOT / index).read_text(encoding="utf-8")
    missing = [f.name for f in RULE_FILES if f"`.claude/rules/{f.name}`" not in text]
    assert RULE_FILES
    assert not missing, f"{index} does not list: {missing}"


def test_path_patterns_match_tracked_files():
    tracked = _tracked_files()
    problems = []
    for rule in RULE_FILES:
        if rule.name in ALWAYS_LOADED:
            continue
        match = FRONT_MATTER_RE.match(rule.read_text(encoding="utf-8"))
        if not match:
            problems.append(f"{rule.name}: no valid `paths:` front matter")
            continue
        for pattern in re.findall(r'"(.+)"', match.group(1)):
            if not any(f.full_match(pattern) for f in tracked):
                problems.append(f"{rule.name}: {pattern} matches no tracked file")
    assert not problems, "\n".join(problems)
