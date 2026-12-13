"""Tests for scripts/check_deploy_ssh_pin.sh (YER-203 SSH host key pin guard)."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_deploy_ssh_pin.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "deploy-caddy.yml"
STRICT = '-o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$HOME/.ssh/known_hosts"'
# The .env upload (YER-239): one ssh call, anchored on what follows its options.
ENV_UPLOAD_TAIL = (
    " ${{ secrets.SSH_USER }}@${{ secrets.SERVER_HOST }}"
    ' "cd ${{ secrets.DEPLOY_PATH }} && umask 077'
)

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def run_guard(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), str(path)], capture_output=True, text=True, check=False
    )


def variant(tmp_path: Path, old: str, new: str, count: int = -1) -> Path:
    text = WORKFLOW.read_text()
    assert old in text, old
    out = tmp_path / "deploy.yml"
    out.write_text(text.replace(old, new, count))
    return out


def test_current_workflow_passes() -> None:
    result = run_guard(WORKFLOW)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "strict+pinned: 6" in result.stdout


def test_reintroduced_ssh_keyscan_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        'chmod 700 "$HOME/.ssh"',
        'chmod 700 "$HOME/.ssh"\n          ssh-keyscan -H "$SERVER_HOST" >> ~/.ssh/known_hosts',
        1,
    )
    result = run_guard(path)
    assert result.returncode == 1
    assert "ssh-keyscan" in result.stdout


def test_chained_ssh_keyscan_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        'chmod 700 "$HOME/.ssh"',
        'chmod 700 "$HOME/.ssh" && ssh-keyscan -H x >> k',
        1,
    )
    assert run_guard(path).returncode == 1


def test_env_upload_without_strict_options_fails(tmp_path: Path) -> None:
    path = variant(tmp_path, f"ssh {STRICT}{ENV_UPLOAD_TAIL}", f"ssh{ENV_UPLOAD_TAIL}")
    result = run_guard(path)
    assert result.returncode == 1
    assert "strict+pinned: 5" in result.stdout


def test_piped_ssh_without_strict_options_fails(tmp_path: Path) -> None:
    path = variant(tmp_path, f"| ssh {STRICT} ", "| ssh ")
    assert run_guard(path).returncode == 1


def test_accept_new_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path, "StrictHostKeyChecking=yes", "StrictHostKeyChecking=accept-new", 1
    )
    assert run_guard(path).returncode == 1


def test_override_after_strict_option_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        "-o ServerAliveInterval=15",
        "-o ServerAliveInterval=15 -o StrictHostKeyChecking=no",
        1,
    )
    result = run_guard(path)
    assert result.returncode == 1
    assert "weakens host key checking" in result.stdout


def test_dev_null_known_hosts_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        "-o ServerAliveInterval=15",
        "-o ServerAliveInterval=15 -o UserKnownHostsFile=/dev/null",
        1,
    )
    assert run_guard(path).returncode == 1


def test_missing_host_key_variable_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path, "${{ vars.PRODUCTION_SSH_HOST_KEY }}", "${{ secrets.SOMETHING_ELSE }}"
    )
    result = run_guard(path)
    assert result.returncode == 1
    assert "PRODUCTION_SSH_HOST_KEY" in result.stdout


def test_comments_do_not_trip_the_guard(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        "      - name: Pin SSH host key",
        "      # ssh-keyscan -H host  (old approach, kept as prose)\n"
        "      - name: Pin SSH host key",
        1,
    )
    assert run_guard(path).returncode == 0


@pytest.mark.parametrize(
    "line",
    [
        "cd /tmp && ssh host true",
        "true; scp file host:/tmp",
        'out=$(ssh host uptime)',
        "rsync -e ssh ./a host:/b",
    ],
)
def test_unpinned_call_in_other_positions_fails(tmp_path: Path, line: str) -> None:
    path = variant(
        tmp_path,
        'chmod 700 "$HOME/.ssh"',
        f'chmod 700 "$HOME/.ssh"\n          {line}',
        1,
    )
    result = run_guard(path)
    assert result.returncode == 1, result.stdout
    assert "strict+pinned: 6" in result.stdout


def test_host_key_bound_in_only_one_job_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        "PRODUCTION_SSH_HOST_KEY: ${{ vars.PRODUCTION_SSH_HOST_KEY }}",
        "PRODUCTION_SSH_HOST_KEY: ${{ secrets.OTHER }}",
        1,
    )
    result = run_guard(path)
    assert result.returncode == 1
    assert "found 1" in result.stdout


def test_multiline_call_with_pinned_continuation_passes(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        f"ssh {STRICT}{ENV_UPLOAD_TAIL}",
        "ssh \\\n            " + STRICT + ENV_UPLOAD_TAIL,
    )
    result = run_guard(path)
    assert result.returncode == 0, result.stdout
    assert "strict+pinned: 6" in result.stdout


def test_multiline_call_without_pin_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        f"ssh {STRICT}{ENV_UPLOAD_TAIL}",
        "ssh \\\n            -o ConnectTimeout=30" + ENV_UPLOAD_TAIL,
    )
    assert run_guard(path).returncode == 1


def test_large_workflow_still_detects_keyscan(tmp_path: Path) -> None:
    # Large input: guards against SIGPIPE + pipefail hiding an early match.
    text = WORKFLOW.read_text().replace(
        'chmod 700 "$HOME/.ssh"',
        'chmod 700 "$HOME/.ssh"\n          ssh-keyscan -H x >> k',
        1,
    )
    path = tmp_path / "deploy.yml"
    path.write_text(text + ("\nenv_pad: " + "x" * 200) * 2000 + "\n")
    assert run_guard(path).returncode == 1
