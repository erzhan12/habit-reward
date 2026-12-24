"""Tests for scripts/pin_ssh_host_key.sh (YER-244 SSH host key pin)."""

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "pin_ssh_host_key.sh"
HOST = "203.0.113.10"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("ssh-keygen") is None,
    reason="needs bash and ssh-keygen",
)


def host_key_line(tmp_path: Path, key_type: str = "ed25519") -> str:
    key_path = tmp_path / f"host_{key_type}"
    subprocess.run(
        ["ssh-keygen", "-t", key_type, "-f", str(key_path), "-N", "", "-q"],
        check=True,
        capture_output=True,
        text=True,
    )
    pub = key_path.with_suffix(".pub").read_text().strip()
    return " ".join(pub.split()[:2])


def run_pin(
    tmp_path: Path,
    *,
    host: str = HOST,
    key: str | None = None,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = os.environ.copy()
    env["HOME"] = str(home)
    env["SERVER_HOST"] = host
    if key is None:
        env.pop("PRODUCTION_SSH_HOST_KEY", None)
    else:
        env["PRODUCTION_SSH_HOST_KEY"] = key
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def known_hosts(tmp_path: Path) -> Path:
    return tmp_path / "home" / ".ssh" / "known_hosts"


def ssh_config(tmp_path: Path) -> Path:
    return tmp_path / "home" / ".ssh" / "config"


def test_valid_key_writes_known_hosts_and_strict_config(tmp_path: Path) -> None:
    key = host_key_line(tmp_path)
    result = run_pin(tmp_path, key=key)
    assert result.returncode == 0, result.stdout + result.stderr
    line = known_hosts(tmp_path).read_text()
    assert line == f"{HOST} {key}\n"
    mode = stat.S_IMODE(known_hosts(tmp_path).stat().st_mode)
    assert mode == 0o600
    config = ssh_config(tmp_path).read_text()
    assert "StrictHostKeyChecking yes" in config
    known = tmp_path / "home" / ".ssh" / "known_hosts"
    assert f'UserKnownHostsFile "{known}"' in config
    assert "SHA256:" in result.stdout or "SHA256:" in result.stderr


def test_trailing_comment_on_the_key_is_ignored(tmp_path: Path) -> None:
    key = host_key_line(tmp_path)
    result = run_pin(tmp_path, key=f"{key} comment from ssh-keygen")
    assert result.returncode == 0, result.stdout + result.stderr
    assert known_hosts(tmp_path).read_text() == f"{HOST} {key}\n"


def test_empty_host_key_variable_fails(tmp_path: Path) -> None:
    result = run_pin(tmp_path, key="")
    assert result.returncode == 1
    assert "PRODUCTION_SSH_HOST_KEY is empty" in result.stdout
    assert not known_hosts(tmp_path).exists()


def test_unset_host_key_variable_fails(tmp_path: Path) -> None:
    result = run_pin(tmp_path, key=None)
    assert result.returncode == 1
    assert "PRODUCTION_SSH_HOST_KEY is empty" in result.stdout


def test_whitespace_only_server_host_fails(tmp_path: Path) -> None:
    key = host_key_line(tmp_path)
    result = run_pin(tmp_path, host="   ", key=key)
    assert result.returncode == 1
    assert "SERVER_HOST is empty" in result.stdout


def test_multiple_lines_fail(tmp_path: Path) -> None:
    key = host_key_line(tmp_path)
    result = run_pin(tmp_path, key=f"{key}\n{key}")
    assert result.returncode == 1
    assert "single line" in result.stdout
    assert not known_hosts(tmp_path).exists()


def test_invalid_key_type_fails(tmp_path: Path) -> None:
    key = host_key_line(tmp_path)
    blob = key.split()[1]
    result = run_pin(tmp_path, key=f"ssh-dss {blob}")
    assert result.returncode == 1
    assert "not a host key line" in result.stdout


def test_non_base64_key_fails(tmp_path: Path) -> None:
    result = run_pin(tmp_path, key="ssh-ed25519 not_base64!")
    assert result.returncode == 1
    assert "not a host key line" in result.stdout


def test_overwrites_known_hosts_instead_of_appending(tmp_path: Path) -> None:
    home_ssh = tmp_path / "home" / ".ssh"
    home_ssh.mkdir(parents=True)
    known_hosts(tmp_path).write_text("old.example ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIA==\n")
    key = host_key_line(tmp_path)
    result = run_pin(tmp_path, key=key)
    assert result.returncode == 0, result.stdout + result.stderr
    text = known_hosts(tmp_path).read_text()
    assert text == f"{HOST} {key}\n"
    assert "old.example" not in text


@pytest.mark.parametrize("key_type", ["rsa", "ecdsa"])
def test_rsa_and_ecdsa_keys_are_accepted(tmp_path: Path, key_type: str) -> None:
    key = host_key_line(tmp_path, key_type=key_type)
    result = run_pin(tmp_path, key=key)
    assert result.returncode == 0, result.stdout + result.stderr
    assert known_hosts(tmp_path).read_text() == f"{HOST} {key}\n"


def test_overwrites_a_weak_ssh_config(tmp_path: Path) -> None:
    home_ssh = tmp_path / "home" / ".ssh"
    home_ssh.mkdir(parents=True)
    ssh_config(tmp_path).write_text("Host *\n  StrictHostKeyChecking no\n")
    key = host_key_line(tmp_path)
    result = run_pin(tmp_path, key=key)
    assert result.returncode == 0, result.stdout + result.stderr
    config = ssh_config(tmp_path).read_text()
    assert "StrictHostKeyChecking yes" in config
    assert "StrictHostKeyChecking no" not in config


def test_ssh_keygen_rejects_base64_that_is_not_a_key(tmp_path: Path) -> None:
    result = run_pin(tmp_path, key="ssh-ed25519 AAAA")
    assert result.returncode != 0
    assert known_hosts(tmp_path).exists()
