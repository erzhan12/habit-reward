"""Tests for deployment/scripts/prune-images.sh and the deploy tags it relies on (YER-241)."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deployment" / "scripts" / "prune-images.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "deploy-caddy.yml"
REPO = "ghcr.io/erzhan12/habit-reward"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

# Fake docker: images come from $IMAGES ("<.Created> <ref> [<build label>]" lines),
# removals go to $RMI_LOG. The label is printed only if the script asks for it.
DOCKER_STUB = """#!/usr/bin/env bash
case "$1 $2" in
  "inspect --type") [ -n "$CURRENT" ] && echo "$CURRENT" ;;
  "image ls") awk 'NF {print $2}' <<< "$IMAGES" ;;
  "image inspect")
    label=0; [[ "$4" == *'index .Config.Labels "org.opencontainers.image.created"'* ]] && label=1
    awk -v r="${@: -1}" -v l="$label" '$2 == r {print (l && $3) ? $3 : $1}' <<< "$IMAGES" ;;
  rmi*) echo "$2" >> "$RMI_LOG"; exit "${RMI_EXIT:-0}" ;;
  *) echo "unexpected docker call: $*" >&2; exit 99 ;;
esac
"""


def sha(char: str) -> str:
    return f"{REPO}:{char * 40}"


def run_prune(
    tmp_path: Path,
    current: str,
    images: dict[str, str],
    *args: str,
    rmi_exit: int = 0,
    labels: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """Run the script and return removed refs.

    ``images`` maps a ref to its .Created day of December, ``labels`` to its build label day.
    """
    label_days = labels or {}
    stub = tmp_path / "docker"
    stub.write_text(DOCKER_STUB)
    stub.chmod(0o755)
    log = tmp_path / "rmi.log"
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "CURRENT": current,
        "IMAGES": "\n".join(
            f"2026-12-{day}T10:00:00Z {ref}"
            + (f" 2026-12-{label_days[ref]}T10:00:00.000Z" if ref in label_days else "")
            for ref, day in images.items()
        ),
        "RMI_LOG": str(log),
        "RMI_EXIT": str(rmi_exit),
    }
    result = subprocess.run(
        ["bash", str(SCRIPT), *args], capture_output=True, text=True, check=False, env=env
    )
    return result, log.read_text().split() if log.exists() else []


def test_keeps_running_and_two_newest(tmp_path: Path) -> None:
    images = {sha("a"): "10", sha("d"): "13", sha("b"): "11", sha("e"): "14", sha("c"): "12"}
    result, removed = run_prune(tmp_path, sha("e"), images)
    assert result.returncode == 0, result.stderr
    assert removed == [sha("b"), sha("a")]


def test_running_image_kept_after_rollback_to_the_oldest(tmp_path: Path) -> None:
    images = {sha("a"): "10", sha("b"): "11", sha("c"): "12", sha("d"): "13"}
    _, removed = run_prune(tmp_path, sha("a"), images)
    assert removed == [sha("b")]


def test_nothing_removed_below_the_limit(tmp_path: Path) -> None:
    images = {f"{REPO}:latest": "10", sha("b"): "11", sha("c"): "12"}
    result, removed = run_prune(tmp_path, sha("c"), images)
    assert result.returncode == 0, result.stderr
    assert removed == []


def test_old_latest_ages_out_but_manual_tags_stay(tmp_path: Path) -> None:
    images = {
        f"{REPO}:backup": "01",
        f"{REPO}:<none>": "02",
        f"{REPO}:latest": "10",
        sha("a"): "11",
        sha("b"): "12",
        sha("c"): "13",
    }
    _, removed = run_prune(tmp_path, sha("c"), images)
    assert removed == [f"{REPO}:latest"]


def test_build_label_wins_over_created_of_a_cached_build(tmp_path: Path) -> None:
    # "a" was rebuilt last from cache: old .Created, newest label. "b" has no label.
    images = {sha("a"): "01", sha("b"): "12", sha("c"): "13", sha("d"): "14"}
    labels = {sha("a"): "20", sha("c"): "13", sha("d"): "14"}
    _, removed = run_prune(tmp_path, sha("d"), images, labels=labels)
    assert removed == [sha("b")]


def test_failed_removal_does_not_stop_the_rest(tmp_path: Path) -> None:
    images = {sha("a"): "10", sha("b"): "11", sha("c"): "12"}
    result, removed = run_prune(tmp_path, sha("c"), images, "1", rmi_exit=1)
    assert result.returncode == 0, result.stderr
    assert removed == [sha("b"), sha("a")]


def test_missing_container_removes_nothing(tmp_path: Path) -> None:
    result, removed = run_prune(tmp_path, "", {sha("a"): "10", sha("b"): "11"}, "1")
    assert result.returncode != 0
    assert removed == []


@pytest.mark.parametrize("keep", ["0", "-1", "x"])
def test_bad_keep_is_refused(tmp_path: Path, keep: str) -> None:
    result, removed = run_prune(tmp_path, sha("a"), {sha("b"): "10"}, keep)
    assert result.returncode == 2
    assert removed == []


def test_workflow_deploys_the_sha_tag_it_builds() -> None:
    text = WORKFLOW.read_text()
    # The pushed tag and the deployed tag must be the same string (full SHA, no prefix).
    assert "type=sha,format=long,prefix=\n" in text
    assert "IMAGE_TAG: ${{ github.sha }}\n" in text
    assert "scripts/prune-images.sh" in text
