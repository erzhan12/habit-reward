#!/usr/bin/env bash
# Guard for YER-203 / YER-244: deploy workflows must keep the pinned SSH host key.
# With no argument, scans every .github/workflows/*.yml (and *.yaml). A file
# argument checks that file; a directory argument scans the YAML files in it.
#
# Every scanned workflow fails on ssh-keyscan, StrictHostKeyChecking=no /
# accept-new / off, or UserKnownHostsFile=/dev/null.
# The deploy workflow (and any file that runs ssh/scp) must also bind
# vars.PRODUCTION_SSH_HOST_KEY in both SSH jobs, call scripts/pin_ssh_host_key.sh
# before the first ssh/scp in those jobs, and keep that script writing
# StrictHostKeyChecking yes plus UserKnownHostsFile for ~/.ssh/known_hosts.
# ssh/scp after sudo, env, xargs, or command count as calls.
# Comments are skipped. Lines ending in a backslash are joined first.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
PIN_SCRIPT="$ROOT/scripts/pin_ssh_host_key.sh"
DEPLOY_WORKFLOW=".github/workflows/deploy-caddy.yml"

extract_code() {
  local f=$1
  grep -vE '^[[:space:]]*#' "$f" | awk '
    /\\$/ { sub(/\\$/, ""); buf = buf $0 " "; next }
    { print buf $0; buf = "" }
    END { if (buf != "") print buf }'
}

# Command positions: line start, after | & ; ( or $(, rsync -e ssh, and after
# sudo / env / xargs / command (with optional flags or VAR=value words).
CALLS='(^[[:space:]]*|[|&;(][[:space:]]*|-e[[:space:]]+"?|(^|[[:space:]])(sudo|env|xargs|command)([[:space:]]+[^[:space:]]+)*[[:space:]]+)(ssh|scp)([[:space:]"]|$)'
KEYSCAN='(^[[:space:]]*|[|;&(][[:space:]]*|run:[[:space:]]+|(sudo|env|xargs|command)([[:space:]]+[^[:space:]]+)*[[:space:]]+)ssh-keyscan([[:space:]]|$)'
WEAK='StrictHostKeyChecking[[:space:]="'"'"']+(no|accept-new|off)|UserKnownHostsFile[[:space:]="'"'"']+/dev/null'

fail() {
  echo "::error file=$1::$2"
  exit 1
}

check_common() {
  local f=$1
  local code=$2
  if grep -Eq "$KEYSCAN" <<< "$code"; then
    fail "$f" "reintroduced a runtime ssh-keyscan (trust on first use); pin vars.PRODUCTION_SSH_HOST_KEY instead"
  fi
  if grep -Eiq "$WEAK" <<< "$code"; then
    fail "$f" "weakens host key checking (StrictHostKeyChecking=no/accept-new/off or UserKnownHostsFile=/dev/null)"
  fi
}

check_pin_script() {
  local f=$1
  if [ ! -f "$PIN_SCRIPT" ]; then
    fail "$f" "scripts/pin_ssh_host_key.sh is missing"
  fi
  local pin
  pin=$(extract_code "$PIN_SCRIPT")
  if grep -Eq "$KEYSCAN" <<< "$pin"; then
    fail "$PIN_SCRIPT" "pin script must not run ssh-keyscan"
  fi
  if grep -Eiq "$WEAK" <<< "$pin"; then
    fail "$PIN_SCRIPT" "pin script weakens host key checking"
  fi
  if ! grep -Eq 'StrictHostKeyChecking[[:space:]]+yes' <<< "$pin" \
     || ! grep -Eq 'UserKnownHostsFile[[:space:]]+' <<< "$pin" \
     || ! grep -Fq '.ssh/known_hosts' <<< "$pin"; then
    fail "$PIN_SCRIPT" "pin script must write StrictHostKeyChecking yes and UserKnownHostsFile for ~/.ssh/known_hosts"
  fi
}

# Jobs that run ssh/scp must call the pin script first. prune-images also
# needs a checkout so that script is on disk.
check_job_order() {
  local f=$1
  awk -v file="$f" -v calls="$CALLS" '
    function reset_job() {
      job_has_ssh = 0
      job_pinned = 0
      job_checkout = 0
    }
    BEGIN { reset_job(); in_prune = 0; prune_checkout = 0; prune_seen = 0 }
    /^[[:space:]]*#/ { next }
    /^  [A-Za-z0-9_-]+:/ {
      if (in_prune && !prune_checkout) {
        print "::error file=" file "::prune-images must check out the repository before pinning the SSH host key"
        exit 1
      }
      in_prune = ($0 ~ /^  prune-images:/)
      if (in_prune) prune_seen = 1
      reset_job()
      next
    }
    {
      if (in_prune && $0 ~ /actions\/checkout@/) {
        job_checkout = 1
        prune_checkout = 1
      }
      if ($0 ~ /scripts\/pin_ssh_host_key\.sh/) job_pinned = 1
      if ($0 ~ calls) {
        job_has_ssh = 1
        if (!job_pinned) {
          print "::error file=" file "::ssh/scp runs before scripts/pin_ssh_host_key.sh in this job"
          exit 1
        }
      }
    }
    END {
      if (in_prune && !prune_checkout) {
        print "::error file=" file "::prune-images must check out the repository before pinning the SSH host key"
        exit 1
      }
    }
  ' "$f"
}

check_deploy() {
  local f=$1
  local code=$2
  local pins calls pin_calls
  pins=$(grep -cE '^[[:space:]]+PRODUCTION_SSH_HOST_KEY:[[:space:]]+\$\{\{[[:space:]]*vars\.PRODUCTION_SSH_HOST_KEY[[:space:]]*\}\}' <<< "$code" || true)
  if [ "${pins:-0}" -lt 2 ]; then
    fail "$f" "PRODUCTION_SSH_HOST_KEY: \${{ vars.PRODUCTION_SSH_HOST_KEY }} must be set in both SSH jobs (found ${pins:-0})"
  fi
  pin_calls=$(grep -cF 'scripts/pin_ssh_host_key.sh' <<< "$code" || true)
  if [ "${pin_calls:-0}" -lt 2 ]; then
    fail "$f" "scripts/pin_ssh_host_key.sh must run in both SSH jobs (found ${pin_calls:-0})"
  fi
  check_pin_script "$f"
  check_job_order "$f"
  calls=$(grep -cE "$CALLS" <<< "$code" || true)
  echo "ssh/scp invocations: ${calls:-0}; pin script calls: ${pin_calls:-0}"
  if [ "${calls:-0}" -eq 0 ]; then
    fail "$f" "deploy workflow has no ssh/scp calls to pin"
  fi
}

needs_deploy_checks() {
  local f=$1
  local code=$2
  local base
  base=$(basename "$f")
  if [ "$base" = "deploy-caddy.yml" ]; then
    return 0
  fi
  if grep -Eq "$CALLS" <<< "$code"; then
    return 0
  fi
  if grep -Fq 'PRODUCTION_SSH_HOST_KEY' <<< "$code"; then
    return 0
  fi
  return 1
}

check_file() {
  local f=$1
  local code
  if [ ! -f "$f" ]; then
    fail "$f" "workflow file is missing"
  fi
  code=$(extract_code "$f")
  check_common "$f" "$code"
  if needs_deploy_checks "$f" "$code"; then
    check_deploy "$f" "$code"
  fi
}

scan_dir() {
  local dir=$1
  local f
  local found=0
  shopt -s nullglob
  for f in "$dir"/*.yml "$dir"/*.yaml; do
    found=1
    check_file "$f"
  done
  shopt -u nullglob
  if [ "$found" -eq 0 ]; then
    fail "$dir" "no workflow YAML files to scan"
  fi
}

if [ "${1:-}" = "" ]; then
  scan_dir "$ROOT/.github/workflows"
  # scan_dir already checked deploy-caddy.yml when it is present.
  if [ ! -f "$ROOT/$DEPLOY_WORKFLOW" ]; then
    fail "$DEPLOY_WORKFLOW" "deploy workflow is missing"
  fi
elif [ -d "$1" ]; then
  scan_dir "$1"
elif [ -f "$1" ]; then
  check_file "$1"
else
  fail "$1" "path is missing"
fi

echo "SSH host key pin OK"
