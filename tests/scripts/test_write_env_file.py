"""Tests for scripts/write_env_file.py (YER-239: production .env, quoted, mode 0600)."""

import importlib.util
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "write_env_file.py"
COMPOSE = ROOT / "deployment" / "docker" / "docker-compose.yml"
WORKFLOW = ROOT / ".github" / "workflows" / "deploy-caddy.yml"

spec = importlib.util.spec_from_file_location("write_env_file", SCRIPT)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

STRONG_KEY = "k3y-" + "abcdefghij" * 5
API_KEY = "0123456789abcdef" * 4  # the shape of `openssl rand -hex 32`
BASE = {"SECRET_KEY": STRONG_KEY, "API_SECRET_KEY": API_KEY, "TELEGRAM_BOT_TOKEN": "123:abc"}


def parse(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        key, _, value = line.partition("=")
        assert value.startswith("'") and value.endswith("'"), line
        out[key] = value[1:-1]
    assert out.pop("COMPOSE_QUOTE_CHECK") == 'ok#1 $x y"z'
    return out


def test_special_characters_survive_single_quoted() -> None:
    secret = "a#b $c%^&*(-_=+) d\"e\\f" + "x" * 40
    values = parse(mod.render({**BASE, "SECRET_KEY": secret}))
    assert values["SECRET_KEY"] == secret


def test_every_key_written_in_order_and_missing_ones_empty() -> None:
    values = parse(mod.render(BASE))
    assert list(values) == list(mod.KEYS)
    assert values["DJANGO_SUPERUSER_EMAIL"] == ""


@pytest.mark.parametrize("key", sorted(mod.REQUIRED))
def test_empty_required_value_fails(key: str) -> None:
    with pytest.raises(mod.EnvFileError, match=rf"(^|\W){key}\b"):
        mod.render({**BASE, key: "  "})


@pytest.mark.parametrize(
    "weak",
    [
        "short-key",
        "django-insecure-" + "a1b2c3d4e5" * 5,
        "your-very-secret-key-at-least-50-characters-long-change-this",
        "your-secret-key-generate-with-python-django-command",
        "ab" * 30,
    ],
)
@pytest.mark.parametrize("key", ["SECRET_KEY", "API_SECRET_KEY"])
def test_weak_secret_key_fails_without_echoing_it(key: str, weak: str) -> None:
    with pytest.raises(mod.EnvFileError, match=f"^{key} ") as exc:
        mod.render({**BASE, key: weak})
    assert weak not in str(exc.value)


def test_same_key_for_both_secrets_fails() -> None:
    with pytest.raises(mod.EnvFileError, match="must differ") as exc:
        mod.render({**BASE, "API_SECRET_KEY": STRONG_KEY + "\n"})
    assert STRONG_KEY not in str(exc.value)


def test_cors_wildcard_fails() -> None:
    with pytest.raises(mod.EnvFileError, match="API_CORS_ORIGINS"):
        mod.render({**BASE, "API_CORS_ORIGINS": "https://a.example,*"})


@pytest.mark.parametrize("key", sorted(mod.LIMIT_FORMATS))
@pytest.mark.parametrize("bad", ["0", "-1", "abc", "10 per minute", "0/m", "10/0m", "10/x"])
def test_bad_limit_fails(key: str, bad: str) -> None:
    with pytest.raises(mod.EnvFileError, match=key):
        mod.render({**BASE, key: bad})


def test_limit_kinds_are_not_mixed_up() -> None:
    for key in mod.LIMIT_FORMATS:
        good, bad = ("5", "5/m") if key.startswith("WEBSOCKET_") else ("5/m", "5")
        assert parse(mod.render({**BASE, key: f" {good} "}))[key] == good
        with pytest.raises(mod.EnvFileError, match=key):
            mod.render({**BASE, key: bad})


def test_blank_limit_becomes_empty_so_the_compose_default_applies() -> None:
    assert parse(mod.render({**BASE, "AUTH_RATE_LIMIT": "  "}))["AUTH_RATE_LIMIT"] == ""


def test_trailing_newline_is_dropped() -> None:
    assert parse(mod.render({**BASE, "TELEGRAM_BOT_TOKEN": "123:abc\r\n"}))[
        "TELEGRAM_BOT_TOKEN"
    ] == "123:abc"


@pytest.mark.parametrize("bad", ["it's", "a\nb", "a\rb", "ends\\"])
def test_unwritable_value_fails_without_echoing_it(bad: str) -> None:
    with pytest.raises(mod.EnvFileError) as exc:
        mod.render({**BASE, "DJANGO_SUPERUSER_EMAIL": bad})
    assert "DJANGO_SUPERUSER_EMAIL" in str(exc.value)
    assert bad not in str(exc.value)


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_cli_writes_mode_0600_and_replaces_wider_file(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text("old")
    target.chmod(0o644)
    env = {"PATH": os.environ.get("PATH", ""), **BASE}
    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(target)],
        env=env, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert parse(target.read_text())["SECRET_KEY"] == STRONG_KEY
    assert not (tmp_path / ".env.tmp").exists()


def test_cli_fails_on_missing_secret_without_writing(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(target)],
        env={"PATH": os.environ.get("PATH", "")}, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 1
    assert "SECRET_KEY" in result.stderr
    assert not target.exists()


def test_workflow_passes_every_key() -> None:
    text = WORKFLOW.read_text()
    block = text[text.index("- name: Create .env file from secrets"):]
    block = block[: block.index("run: python3 scripts/write_env_file.py .env")]
    for key in mod.KEYS:
        assert f"          {key}: " in block, key


def test_env_file_is_created_before_the_server_is_touched() -> None:
    text = WORKFLOW.read_text()
    deploy = text[text.index("    name: Deploy to Production"):]
    created = deploy.index("- name: Create .env file from secrets")
    assert created < deploy.index("- name: Install SSH key") < deploy.index("ssh -o")


def test_workflow_cors_origins_pass_the_startup_check() -> None:
    from src.api.config import APISettings

    origins = re.search(r"(?m)^          API_CORS_ORIGINS: (.+)$", WORKFLOW.read_text())
    assert origins
    config = APISettings(_env_file=None, api_secret_key=API_KEY, api_cors_origins=origins.group(1))
    config.check_startup(debug=False)
    assert config.cors_origins_list


def _compose_references() -> dict[str, str | None]:
    """Variables docker-compose.yml passes to web under the same name, with defaults."""
    found = re.findall(r"(?m)^      ([A-Z_]+): \$\{\1(?::-([^}]*))?\}$", COMPOSE.read_text())
    return dict(found)


def test_compose_passes_every_app_key_to_the_container() -> None:
    # Read by compose itself, or fixed there.
    not_passed = {"DATABASE_URL", "DOCKER_REGISTRY", "DOCKER_IMAGE_NAME", "IMAGE_TAG", "DOMAIN"}
    assert set(mod.KEYS) - set(_compose_references()) == not_passed


def test_compose_limit_defaults_match_settings() -> None:
    settings = (ROOT / "src" / "habit_reward_project" / "settings.py").read_text()
    defaults = _compose_references()
    for key in mod.LIMIT_FORMATS:
        match = re.search(rf"(?m)^{key} = \w+\('{key}', default='?([^')]+)'?\)", settings)
        assert match, key
        assert defaults[key] == match.group(1), key


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_env_production_is_not_tracked() -> None:
    result = subprocess.run(
        ["git", "ls-files", "--error-unmatch", "deployment/docker/.env.production"],
        cwd=ROOT, capture_output=True, check=False,
    )
    if b"not a git repository" in result.stderr:
        pytest.skip("not a git checkout")
    assert result.returncode != 0


def test_write_failure_leaves_no_tmp_and_reraises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(mod.os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        mod.write(tmp_path / ".env", "X='1'\n")
    assert list(tmp_path.iterdir()) == []


def test_empty_warnings_name_keys_only() -> None:
    assert mod.empty_warnings({**BASE, "ALLOWED_HOSTS": "h"}) == [
        "CSRF_TRUSTED_ORIGINS",
        "DJANGO_SUPERUSER_PASSWORD",
    ]


def test_workflow_checks_staged_env_with_same_canary() -> None:
    text = WORKFLOW.read_text()
    canary = mod.QUOTE_CHECK_LINE.split("=", 1)[1].strip("'")
    assert canary == 'ok#1 $x y"z'
    deploy = text[text.index("- name: Deploy containers with Caddy"):]
    deploy = deploy[deploy.index("flock -w 900 9"):]  # check + mv happen under the lock
    check = deploy[: deploy.index("up -d --no-deps --pull never web")]
    assert "${COMPOSE_QUOTE_CHECK}" in check
    # The workflow's ERE must accept how compose prints the canary ($ as $$,
    # maybe double-quoted) and reject it when the single quotes leaked in.
    ere = re.search(r"grep -Eq '([^']+)' <<< \"\$quote_out\"", check)
    assert ere, "quote check grep not found"
    pattern = re.compile(ere.group(1).replace("[[:space:]]", r"\s"))
    printed = canary.replace("$", "$$")
    escaped = printed.replace('"', '\\"')
    assert pattern.search(f"      Q: {printed}")
    assert pattern.search(f'      Q: "{escaped}"')
    assert not pattern.search(f"      Q: '{printed}'")
    assert "--env-file .env.new" in check
    # The staged file goes live only after the check and the image pull.
    assert check.index("config)") < check.index(" pull web") < check.index("mv -f .env.new .env")
    # Before the swap the live .env may not exist (first install): use .env.new only.
    before_mv = check[: check.index("mv -f .env.new .env")]
    assert "--env-file .env " not in before_mv, "compose reads the live .env before the swap"
    copy = text[text.index("- name: Copy .env file to server"):]
    copy = copy[: copy.index("- name: Deploy containers with Caddy")]
    assert "mv -f" not in copy


def test_missing_rules_file_exits_with_error(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="::error::.*not found"):
        mod._load_secret_key_rules(tmp_path / "secret_key.py")


def test_broken_rules_file_exits_with_error(tmp_path: Path) -> None:
    broken = tmp_path / "secret_key.py"
    broken.write_text("raise RuntimeError('boom')\n")
    with pytest.raises(SystemExit, match="::error::.*boom"):
        mod._load_secret_key_rules(broken)
