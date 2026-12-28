#!/usr/bin/env python3
"""Fail only on Pyright "Argument missing" diagnostics (issue #181).

A call that forgets a required argument is a runtime TypeError, but full
Pyright reports thousands of other diagnostics on this codebase (Django model
attributes, Optional access), so a plain Pyright run cannot gate CI. This
wrapper runs Pyright on src/ and tests/ and keeps only `reportCallIssue`
diagnostics whose message contains "Argument missing".

Usage: uv run python scripts/ci/check_pyright_missing_args.py
Pyright itself is run through `uvx pyright@<version>` with a pinned version,
so CI does not change behaviour when a new Pyright is released.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

PYRIGHT_VERSION = "1.1.414"
ROOT = Path(__file__).resolve().parents[2]
TARGETS = ["src", "tests"]


def main() -> int:
    if shutil.which("uvx") is None:
        print("uvx not found; install uv to run Pyright", file=sys.stderr)
        return 2
    python = ROOT / ".venv" / "bin" / "python"
    cmd = ["uvx", f"pyright@{PYRIGHT_VERSION}", "--outputjson"]
    if python.exists():
        cmd += ["--pythonpath", str(python)]
    cmd += TARGETS
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError:
        sys.stderr.write(proc.stdout + proc.stderr)
        print("Pyright did not produce a JSON report", file=sys.stderr)
        return 2

    summary = report.get("summary", {})
    findings = [
        d
        for d in report.get("generalDiagnostics", [])
        if d.get("rule") == "reportCallIssue" and "Argument missing" in d.get("message", "")
    ]
    print(
        f"Pyright {report.get('version')}: {summary.get('filesAnalyzed')} files analyzed, "
        f"{len(findings)} call(s) with a missing argument"
    )
    for d in findings:
        path = Path(d["file"])
        try:
            path = path.relative_to(ROOT)
        except ValueError:
            pass
        line = d["range"]["start"]["line"] + 1
        print(f"{path}:{line}: {d['message'].splitlines()[0]}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
