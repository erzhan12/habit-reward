#!/usr/bin/env bash
# Guard for YER-203: the deploy workflow must keep the pinned SSH host key.
# Fails when deploy-caddy.yml runs ssh-keyscan again, or when any ssh/scp
# call (at a line start, after | && ; ( $(, or rsync -e ssh) lacks
# StrictHostKeyChecking=yes plus UserKnownHostsFile=$HOME/.ssh/known_hosts.
# It also fails on any StrictHostKeyChecking=no/accept-new/off or
# UserKnownHostsFile=/dev/null, even on a line that has the strict options.
# Comments are skipped, so prose that names these tools does not trip it.
# Lines ending in a backslash are joined first, so options on a continuation
# line count for the call they belong to.
set -euo pipefail

f="${1:-.github/workflows/deploy-caddy.yml}"
# Drop comment lines, then join backslash continuations into one line.
code=$(grep -vE '^[[:space:]]*#' "$f" | awk '
  /\\$/ { sub(/\\$/, ""); buf = buf $0 " "; next }
  { print buf $0; buf = "" }
  END { if (buf != "") print buf }')
# Matches below read here-strings, not pipes: with pipefail, grep -q closing a
# pipe early could kill printf with SIGPIPE and turn a match into a miss.

if grep -Eq '(^[[:space:]]*|[|;&(][[:space:]]*|run:[[:space:]]+)ssh-keyscan([[:space:]]|$)' <<< "$code"; then
  echo "::error file=$f::reintroduced a runtime ssh-keyscan (trust on first use); pin vars.PRODUCTION_SSH_HOST_KEY instead"
  exit 1
fi

# Bound in an env: entry of both the deploy and prune-images jobs.
pins=$(grep -cE '^[[:space:]]+PRODUCTION_SSH_HOST_KEY:[[:space:]]+\$\{\{[[:space:]]*vars\.PRODUCTION_SSH_HOST_KEY[[:space:]]*\}\}' <<< "$code" || true)
if [ "${pins:-0}" -lt 2 ]; then
  echo "::error file=$f::PRODUCTION_SSH_HOST_KEY: \${{ vars.PRODUCTION_SSH_HOST_KEY }} must be set in both SSH jobs (found ${pins:-0})"
  exit 1
fi

if grep -Eiq 'StrictHostKeyChecking[[:space:]]*=[[:space:]]*"?(no|accept-new|off)|UserKnownHostsFile[[:space:]]*=[[:space:]]*"?/dev/null' <<< "$code"; then
  echo "::error file=$f::weakens host key checking (StrictHostKeyChecking=no/accept-new/off or UserKnownHostsFile=/dev/null)"
  exit 1
fi

# Command positions: line start, after | & ; ( or $(, and rsync -e ssh.
calls='(^[[:space:]]*|[|&;(][[:space:]]*|-e[[:space:]]+"?)(ssh|scp)[[:space:]"]'
total=$(grep -cE "$calls" <<< "$code" || true)
strict=$(grep -E "$calls" <<< "$code" \
  | grep 'StrictHostKeyChecking=yes' \
  | grep -cF 'UserKnownHostsFile=$HOME/.ssh/known_hosts' || true)
echo "ssh/scp invocations: ${total:-0}; strict+pinned: ${strict:-0}"
if [ "${total:-0}" -eq 0 ] || [ "${strict:-0}" -ne "${total:-0}" ]; then
  echo "::error file=$f::not every ssh/scp carries StrictHostKeyChecking=yes + UserKnownHostsFile=\$HOME/.ssh/known_hosts"
  grep -E "$calls" <<< "$code" | grep -v 'StrictHostKeyChecking=yes' || true
  exit 1
fi
echo "SSH host key pin OK"
