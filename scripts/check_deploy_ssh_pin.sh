#!/usr/bin/env bash
# Guard for YER-203 / YER-244: deploy workflows must keep the pinned SSH host key.
# With no argument, scans every .github/workflows/*.yml (and *.yaml). A file
# argument checks that file; a directory argument scans the YAML files in it.
#
# Every scanned workflow fails on ssh-keyscan, on StrictHostKeyChecking values
# other than yes/true, on a UserKnownHostsFile other than the pinned
# ~/.ssh/known_hosts, on GlobalKnownHostsFile, and on ssh/scp -F (which would
# skip the pin config).
# The deploy workflow (and any file that binds PRODUCTION_SSH_HOST_KEY or calls
# the pin script) must also bind vars.PRODUCTION_SSH_HOST_KEY in both SSH jobs,
# call scripts/pin_ssh_host_key.sh before the first ssh/scp in those jobs, and
# keep that script writing StrictHostKeyChecking yes plus UserKnownHostsFile
# for ~/.ssh/known_hosts.
# ssh/scp after sudo, env, xargs, or command count as calls when those prefixes
# sit at a command position.
# Comments are skipped. Lines ending in a backslash are joined first.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
PIN_SCRIPT="${PIN_SSH_HOST_KEY_SCRIPT:-$ROOT/scripts/pin_ssh_host_key.sh}"
DEPLOY_WORKFLOW=".github/workflows/deploy-caddy.yml"

extract_code() {
  local f=$1
  grep -vE '^[[:space:]]*#' "$f" | awk '
    /\\$/ { sub(/\\$/, ""); buf = buf $0 " "; next }
    { print buf $0; buf = "" }
    END { if (buf != "") print buf }'
}

# Command positions: line start, after | & ; ( or $(, run:, rsync -e ssh, and
# sudo / env / xargs / command only at those same positions.
CMD_POS='(^[[:space:]]*|[|&;(][[:space:]]*|run:[[:space:]]+|-e[[:space:]]+"?)'
WRAP='((sudo|env|xargs|command)([[:space:]]+[^[:space:]]+)*[[:space:]]+)?'
CALLS="${CMD_POS}${WRAP}(ssh|scp)([[:space:]\"']|$)"
KEYSCAN="${CMD_POS}${WRAP}ssh-keyscan([[:space:]]|$)"
PINNED_KNOWN_HOSTS='^"?(\$HOME|\$\{HOME\}|~)/\.ssh/known_hosts"?$'

fail() {
  echo "::error file=$1::$2"
  exit 1
}

strip_quotes() {
  local val=$1
  val=${val#\"}
  val=${val%\"}
  val=${val#\'}
  val=${val%\'}
  printf '%s' "$val"
}

check_host_key_options() {
  local f=$1
  local code=$2
  local raw val

  while IFS= read -r raw; do
    [ -z "$raw" ] && continue
    val=$(strip_quotes "$raw")
    case "${val,,}" in
      yes|true) ;;
      *) fail "$f" "weakens host key checking (StrictHostKeyChecking=$val)" ;;
    esac
  done < <(grep -Eio 'StrictHostKeyChecking[[:space:]="'"'"']+[^[:space:]"'"'"']+' <<< "$code" \
    | sed -E 's/.*[Ss]trict[Hh]ost[Kk]ey[Cc]hecking[[:space:]="'"'"']+//')

  while IFS= read -r raw; do
    [ -z "$raw" ] && continue
    val=$(strip_quotes "$raw")
    if ! grep -Eq "$PINNED_KNOWN_HOSTS" <<< "$val"; then
      fail "$f" "UserKnownHostsFile must be the pinned ~/.ssh/known_hosts (found $val)"
    fi
  done < <(grep -Eio 'UserKnownHostsFile[[:space:]="'"'"']+[^[:space:]"'"'"']+' <<< "$code" \
    | sed -E 's/.*[Uu]ser[Kk]nown[Hh]osts[Ff]ile[[:space:]="'"'"']+//')

  if grep -Eiq 'GlobalKnownHostsFile' <<< "$code"; then
    fail "$f" "GlobalKnownHostsFile can add unpinned host keys"
  fi

  if grep -E "$CALLS" <<< "$code" | grep -Eq '(^|[[:space:]])-F([[:space:]]|$|=|/|[^[:space:]])'; then
    fail "$f" "ssh/scp -F skips the pinned ~/.ssh/config"
  fi
}

check_common() {
  local f=$1
  local code=$2
  if grep -Eq "$KEYSCAN" <<< "$code"; then
    fail "$f" "reintroduced a runtime ssh-keyscan (trust on first use); pin vars.PRODUCTION_SSH_HOST_KEY instead"
  fi
  check_host_key_options "$f" "$code"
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
  check_host_key_options "$PIN_SCRIPT" "$pin"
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
      if ($0 ~ /run:[[:space:]]+.*scripts\/pin_ssh_host_key\.sh/) job_pinned = 1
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
  pin_calls=$(grep -cE 'run:[[:space:]]+.*scripts/pin_ssh_host_key\.sh' <<< "$code" || true)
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
  if grep -Fq 'PRODUCTION_SSH_HOST_KEY' <<< "$code"; then
    return 0
  fi
  if grep -Eq 'run:[[:space:]]+.*scripts/pin_ssh_host_key\.sh' <<< "$code"; then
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
