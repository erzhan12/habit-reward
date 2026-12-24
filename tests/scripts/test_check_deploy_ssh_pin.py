"""Tests for scripts/check_deploy_ssh_pin.sh (YER-203 / YER-244 SSH pin guard)."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_deploy_ssh_pin.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "deploy-caddy.yml"
PIN_CALL = "run: bash scripts/pin_ssh_host_key.sh"
ENV_UPLOAD = (
    "ssh ${{ secrets.SSH_USER }}@${{ secrets.SERVER_HOST }}"
    ' "cd ${{ secrets.DEPLOY_PATH }} && umask 077'
)

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def run_guard(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), *[str(a) for a in args]],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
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
    assert "ssh/scp invocations: 6" in result.stdout
    assert "pin script calls: 2" in result.stdout


def test_default_scan_of_all_workflows_passes() -> None:
    result = run_guard()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SSH host key pin OK" in result.stdout


def test_reintroduced_ssh_keyscan_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        PIN_CALL,
        PIN_CALL + '\n          ssh-keyscan -H "$SERVER_HOST" >> ~/.ssh/known_hosts',
        1,
    )
    result = run_guard(path)
    assert result.returncode == 1
    assert "ssh-keyscan" in result.stdout


def test_chained_ssh_keyscan_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        PIN_CALL,
        PIN_CALL + " && ssh-keyscan -H x >> k",
        1,
    )
    assert run_guard(path).returncode == 1


def test_harmless_ssh_mention_in_other_workflow_passes(tmp_path: Path) -> None:
    other = tmp_path / "notes.yml"
    other.write_text(
        "jobs:\n  x:\n    steps:\n      - name: Run command via ssh\n        run: echo ok\n"
    )
    result = run_guard(other)
    assert result.returncode == 0, result.stdout + result.stderr


def test_ssh_keyscan_in_another_workflow_fails(tmp_path: Path) -> None:
    other = tmp_path / "ci.yml"
    other.write_text("jobs:\n  x:\n    steps:\n      - run: ssh-keyscan example.com\n")
    result = run_guard(other)
    assert result.returncode == 1
    assert "ssh-keyscan" in result.stdout


def test_strict_host_key_checking_no_in_another_workflow_fails(tmp_path: Path) -> None:
    other = tmp_path / "extra.yml"
    other.write_text(
        "jobs:\n  x:\n    steps:\n      - run: ssh -o StrictHostKeyChecking=no host true\n"
    )
    result = run_guard(other)
    assert result.returncode == 1
    assert "weakens host key checking" in result.stdout


def test_directory_scan_fails_on_keyscan_in_any_workflow(tmp_path: Path) -> None:
    (tmp_path / "ok.yml").write_text("jobs:\n  x:\n    steps:\n      - run: echo ok\n")
    (tmp_path / "bad.yml").write_text(
        "jobs:\n  x:\n    steps:\n      - run: ssh-keyscan example.com\n"
    )
    result = run_guard(tmp_path)
    assert result.returncode == 1
    assert "ssh-keyscan" in result.stdout


def test_env_upload_before_pin_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        PIN_CALL,
        "run: echo skip-pin",
        1,
    )
    result = run_guard(path)
    assert result.returncode == 1
    assert "pin_ssh_host_key.sh" in result.stdout


@pytest.mark.parametrize(
    "value",
    ["accept-new", "false", "No", "off", "ask"],
)
def test_non_strict_host_key_checking_fails(tmp_path: Path, value: str) -> None:
    path = variant(
        tmp_path,
        "ssh -o ServerAliveInterval=15",
        f"ssh -o StrictHostKeyChecking={value} -o ServerAliveInterval=15",
        1,
    )
    result = run_guard(path)
    assert result.returncode == 1
    assert "weakens host key checking" in result.stdout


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


def test_custom_known_hosts_file_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        "-o ServerAliveInterval=15",
        "-o ServerAliveInterval=15 -o UserKnownHostsFile=/tmp/x",
        1,
    )
    result = run_guard(path)
    assert result.returncode == 1
    assert "UserKnownHostsFile" in result.stdout


def test_ssh_dash_f_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        "ssh -o ServerAliveInterval=15",
        "ssh -F /dev/null -o ServerAliveInterval=15",
        1,
    )
    result = run_guard(path)
    assert result.returncode == 1
    assert "ssh/scp -F" in result.stdout


def test_global_known_hosts_file_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        "-o ServerAliveInterval=15",
        "-o ServerAliveInterval=15 -o GlobalKnownHostsFile=/tmp/extra",
        1,
    )
    result = run_guard(path)
    assert result.returncode == 1
    assert "GlobalKnownHostsFile" in result.stdout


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
        "out=$(ssh host uptime)",
        "rsync -e ssh ./a host:/b",
        "sudo ssh host true",
        "env FOO=1 ssh host true",
        "xargs ssh host",
        "command ssh host true",
    ],
)
def test_ssh_before_pin_in_other_positions_fails(tmp_path: Path, line: str) -> None:
    path = variant(
        tmp_path,
        "      - name: Install SSH key",
        f"      - name: Early ssh\n        run: {line}\n      - name: Install SSH key",
        1,
    )
    result = run_guard(path)
    assert result.returncode == 1, result.stdout
    assert "before scripts/pin_ssh_host_key.sh" in result.stdout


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


def test_missing_prune_checkout_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        "      - name: Checkout code\n"
        "        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1\n"
        "        with:\n"
        "          persist-credentials: false\n"
        "\n"
        "      - name: Install SSH key\n",
        "      - name: Install SSH key\n",
        1,
    )
    result = run_guard(path)
    assert result.returncode == 1
    assert "prune-images must check out" in result.stdout


def test_multiline_call_after_pin_passes(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        ENV_UPLOAD,
        "ssh \\\n            ${{ secrets.SSH_USER }}@${{ secrets.SERVER_HOST }}"
        ' "cd ${{ secrets.DEPLOY_PATH }} && umask 077',
    )
    result = run_guard(path)
    assert result.returncode == 0, result.stdout
    assert "ssh/scp invocations: 6" in result.stdout


def test_multiline_call_before_pin_fails(tmp_path: Path) -> None:
    path = variant(
        tmp_path,
        "      - name: Install SSH key",
        "      - name: Early ssh\n        run: |\n"
        "          ssh \\\n            host true\n"
        "      - name: Install SSH key",
        1,
    )
    assert run_guard(path).returncode == 1


def test_weakened_pin_script_fails(tmp_path: Path) -> None:
    weak = tmp_path / "pin_ssh_host_key.sh"
    weak.write_text(
        "#!/usr/bin/env bash\n"
        "Host *\n"
        "  StrictHostKeyChecking no\n"
        "  UserKnownHostsFile /tmp/x\n"
    )
    result = subprocess.run(
        ["bash", str(SCRIPT), str(WORKFLOW)],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
        env={**os.environ, "PIN_SSH_HOST_KEY_SCRIPT": str(weak)},
    )
    assert result.returncode == 1
    assert "weakens host key checking" in result.stdout or "UserKnownHostsFile" in result.stdout


def test_large_workflow_still_detects_keyscan(tmp_path: Path) -> None:
    # Large input: guards against SIGPIPE + pipefail hiding an early match.
    text = WORKFLOW.read_text().replace(
        PIN_CALL,
        PIN_CALL + "\n          ssh-keyscan -H x >> k",
        1,
    )
    path = tmp_path / "deploy.yml"
    path.write_text(text + ("\nenv_pad: " + "x" * 200) * 2000 + "\n")
    assert run_guard(path).returncode == 1
