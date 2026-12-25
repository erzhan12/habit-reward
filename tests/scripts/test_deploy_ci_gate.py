"""YER-250: the deploy test gate must reuse the same checks as PR CI."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CI = ROOT / ".github" / "workflows" / "ci.yml"
DEPLOY = ROOT / ".github" / "workflows" / "deploy-caddy.yml"


def _top_level_block(text: str, key: str) -> str:
    match = re.search(rf"(?m)^{re.escape(key)}:\n((?:^[ \t].*\n|\n)*)", text)
    assert match, f"missing top-level key {key!r}"
    return match.group(1)


def _job_block(text: str, job: str) -> str:
    jobs = _top_level_block(text, "jobs")
    match = re.search(
        rf"(?m)^  {re.escape(job)}:\n((?:^    .*\n|^[ \t]*\n)*)",
        jobs,
    )
    assert match, f"missing job {job!r}"
    return match.group(1)


def test_ci_workflow_is_callable_from_deploy() -> None:
    text = CI.read_text()
    triggers = _top_level_block(text, "on")
    assert re.search(r"(?m)^  workflow_call:\s*$", triggers)
    assert re.search(r"(?m)^  pull_request:\s*$", triggers)
    jobs = _top_level_block(text, "jobs")
    for job in ("backend", "frontend", "caddyfile"):
        assert re.search(rf"(?m)^  {job}:\s*$", jobs), job


def test_deploy_test_job_calls_ci_workflow() -> None:
    text = DEPLOY.read_text()
    test = _job_block(text, "test")
    assert re.search(r"(?m)^    uses: \./\.github/workflows/ci\.yml\s*$", test)
    assert re.search(r"(?m)^      contents: read\s*$", test)
    assert not re.search(r"(?m)^    steps:\s*$", test)
    assert "npx --yes" not in text
    assert 'uv pip install --system ".[dev]"' not in text


def test_deploy_build_waits_for_ci_and_ssh_pin() -> None:
    text = DEPLOY.read_text()
    build = _job_block(text, "build")
    needs = re.search(r"(?m)^    needs: \[([^\]]+)\]\s*$", build)
    assert needs, "build.needs must be a list"
    assert {part.strip() for part in needs.group(1).split(",")} == {"ssh-pin", "test"}
    ssh_pin = _job_block(text, "ssh-pin")
    assert re.search(
        r"(?m)^        run: bash scripts/check_deploy_ssh_pin\.sh\s*$",
        ssh_pin,
    )


def test_ci_concurrency_does_not_cancel_deploy_runs() -> None:
    concurrency = _top_level_block(CI.read_text(), "concurrency")
    assert "github.event_name" in concurrency
    assert (
        "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in concurrency
    )


def test_only_main_triggers_a_deploy() -> None:
    text = DEPLOY.read_text()
    push = _top_level_block(text, "on").split("paths-ignore:")[0]
    assert re.findall(r"(?m)^      - (.+)$", push) == ["main"]
    refs = re.findall(r"github\.ref == '([^']+)'", text)
    assert refs and set(refs) == {"refs/heads/main"}


def test_ci_and_image_install_from_the_lockfile() -> None:
    """YER-243: production must get the dependency versions that CI tested."""
    assert (ROOT / "uv.lock").is_file()
    assert re.search(r"(?m)^        run: uv sync --locked$", CI.read_text())
    dockerfile = (ROOT / "deployment" / "docker" / "Dockerfile").read_text()
    assert "COPY pyproject.toml uv.lock ./" in dockerfile
    assert "uv export --locked" in dockerfile
    assert "-r pyproject.toml" not in dockerfile
