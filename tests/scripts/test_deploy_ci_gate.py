"""YER-250: the deploy test gate must reuse the same checks as PR CI."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CI = ROOT / ".github" / "workflows" / "ci.yml"
DEPLOY = ROOT / ".github" / "workflows" / "deploy-caddy.yml"


def test_ci_workflow_is_callable_from_deploy() -> None:
    text = CI.read_text()
    assert "\n  workflow_call:\n" in text
    assert "\n  pull_request:\n" in text


def test_deploy_test_job_calls_ci_workflow() -> None:
    text = DEPLOY.read_text()
    test = text[text.index("\n  test:\n") : text.index("\n  build:\n")]
    assert "uses: ./.github/workflows/ci.yml" in test
    assert "contents: read" in test
    assert "steps:" not in test
    assert "npx --yes" not in text
    assert 'uv pip install --system ".[dev]"' not in text


def test_deploy_build_waits_for_ci_and_ssh_pin() -> None:
    text = DEPLOY.read_text()
    assert "needs: [ssh-pin, test]" in text
    ssh_pin = text[text.index("\n  ssh-pin:\n") : text.index("\n  test:\n")]
    assert "bash scripts/check_deploy_ssh_pin.sh" in ssh_pin


def test_ci_concurrency_does_not_cancel_deploy_runs() -> None:
    text = CI.read_text()
    assert "group: ci-${{ github.event_name }}-" in text
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in text
