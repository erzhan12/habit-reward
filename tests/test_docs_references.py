"""Commands and files named in active docs exist (issues #181, #191).

Checked: `manage.py <cmd>`, `scripts/...`, `make <target>` and Markdown files
under `.claude/rules/`, `.claude/commands/` and `.claude/agents/`.

Docs drift when a command is renamed or a script moves (README named the
nonexistent `cleanup_expired_web_logins`, deployment docs kept `scripts/...`
after the scripts moved to `deployment/scripts/`). This test scans the active
Markdown docs and `.clinerules`, and fails on a reference that points to nothing.

Historical records are skipped: feature plans and reviews under
`docs/features/`, the `docs/simple-deployment/` plan, and `TODO.md`, which
names files that are planned but not written yet.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXCLUDED_PREFIXES = ("docs/features/", "docs/simple-deployment/")
EXCLUDED_FILES = {"TODO.md"}

# Django's built-in commands used in the docs, plus this project's own commands.
DJANGO_BUILTIN_COMMANDS = {
    "changepassword",
    "check",
    "collectstatic",
    "compilemessages",
    "createsuperuser",
    "dbshell",
    "dumpdata",
    "flush",
    "inspectdb",
    "loaddata",
    "makemessages",
    "makemigrations",
    "migrate",
    "runserver",
    "shell",
    "showmigrations",
    "sqlmigrate",
    "startapp",
    "startproject",
    "test",
}

MANAGE_RE = re.compile(r"manage\.py\s+([a-z][a-z0-9_]*)")
# Not preceded by a word character, `.`, `-` or `/`, so `deployment/scripts/x`
# is matched as a whole and `myscripts/x` is not matched.
SCRIPT_RE = re.compile(r"(?<![\w/.-])\.?/?((?:deployment/)?scripts/[A-Za-z0-9_./-]*[A-Za-z0-9_/-])")
# Only commands: `make x` in inline code, or a line of a code block that starts with it.
MAKE_INLINE_RE = re.compile(r"`make ([a-z][a-z0-9_-]*)")
MAKE_LINE_RE = re.compile(r"^\s*(?:\$ )?make ([a-z][a-z0-9_-]*)")
MAKE_TARGET_RE = re.compile(r"^([a-zA-Z0-9_-]+):(?!=)", re.MULTILINE)
CLAUDE_FILE_RE = re.compile(r"\.claude/(?:rules|commands|agents)/[\w-]+\.md")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
CD_RE = re.compile(r"^\s*cd\s+(\S+)")
SERVER_DIR = "/home/deploy/habit_reward_bot"


def _active_docs() -> list[str]:
    files = subprocess.run(
        ["git", "ls-files", "-z", "*.md", ".clinerules"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.split("\0")
    files = [f for f in files if f]
    return [
        f
        for f in files
        if f not in EXCLUDED_FILES and not f.startswith(EXCLUDED_PREFIXES)
    ]


def _project_commands() -> set[str]:
    return {
        p.stem
        for p in ROOT.glob("src/*/management/commands/*.py")
        if not p.stem.startswith("_")
    }


def _make_targets() -> set[str]:
    return set(MAKE_TARGET_RE.findall((ROOT / "Makefile").read_text(encoding="utf-8")))


def _script_exists(ref: str, doc: str, cwd: str | None) -> bool:
    candidates = [ROOT / ref, (ROOT / doc).parent / ref]
    if cwd == "deployment":
        # Inside a `cd deployment` block, `scripts/x` is `deployment/scripts/x`.
        candidates.append(ROOT / "deployment" / ref)
    if cwd == SERVER_DIR and ref.startswith("scripts/"):
        # The deploy unpacks `deployment/` flat into the server directory.
        candidates.append(ROOT / "deployment" / ref)
    return any(c.exists() for c in candidates)


def _problems() -> tuple[list[str], int]:
    commands = DJANGO_BUILTIN_COMMANDS | _project_commands()
    make_targets = _make_targets()
    problems: list[str] = []
    checked = 0
    for doc in _active_docs():
        in_fence = False
        cwd = None
        for lineno, line in enumerate((ROOT / doc).read_text(encoding="utf-8").splitlines(), 1):
            if FENCE_RE.match(line):
                in_fence = not in_fence
                cwd = None
                continue
            if in_fence:
                cd = CD_RE.match(line)
                if cd:
                    cwd = cd.group(1).rstrip("/")
            for m in MANAGE_RE.finditer(line):
                checked += 1
                if m.group(1) not in commands:
                    problems.append(f"{doc}:{lineno}: manage.py {m.group(1)} is not a known command")
            make_refs = MAKE_LINE_RE.findall(line) if in_fence else MAKE_INLINE_RE.findall(line)
            for target in make_refs:
                checked += 1
                if target not in make_targets:
                    problems.append(f"{doc}:{lineno}: make {target} is not a Makefile target")
            for ref in CLAUDE_FILE_RE.findall(line):
                checked += 1
                if not (ROOT / ref).exists():
                    problems.append(f"{doc}:{lineno}: {ref} does not exist")
            for m in SCRIPT_RE.finditer(line):
                ref = m.group(1)
                # A glob or a prefix of one (`scripts/deploy*.sh`) names no single file.
                if "*" in line[m.end() : m.end() + 1] or ref.endswith("/"):
                    continue
                # Quoted error output ("scripts/deploy.sh: No such file...") is not a link.
                if "No such file" in line:
                    continue
                checked += 1
                if not _script_exists(ref, doc, cwd if in_fence else None):
                    problems.append(f"{doc}:{lineno}: {ref} does not exist")
    return problems, checked


def test_active_docs_reference_existing_commands_and_scripts():
    problems, checked = _problems()
    assert checked >= 20, f"only {checked} references found; the scanner is broken"
    assert not problems, "Broken references in active docs:\n" + "\n".join(problems)
