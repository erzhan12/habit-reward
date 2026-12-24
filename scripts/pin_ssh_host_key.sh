#!/usr/bin/env bash
# Pin the production SSH host key for deploy jobs (YER-203 / YER-244).
# Reads SERVER_HOST and PRODUCTION_SSH_HOST_KEY from the environment, overwrites
# ~/.ssh/known_hosts with that one entry, and writes ~/.ssh/config so later
# ssh/scp calls use StrictHostKeyChecking=yes against the pinned file.
set -euo pipefail

if [ -z "${SERVER_HOST//[[:space:]]/}" ]; then
  echo "::error::Secret SERVER_HOST is empty."
  exit 1
fi

# Expected value: "<type> <base64>", e.g. "ssh-ed25519 AAAA...", one line.
key=$(printf '%s' "${PRODUCTION_SSH_HOST_KEY:-}" | sed '/^[[:space:]]*$/d')
if [ -z "$key" ]; then
  echo "::error::Repository variable PRODUCTION_SSH_HOST_KEY is empty. Set it to the server's host key ('ssh-ed25519 AAAA...'), the same value as in progrev-stories."
  exit 1
fi
if [ "$(printf '%s\n' "$key" | wc -l)" -ne 1 ]; then
  echo "::error::PRODUCTION_SSH_HOST_KEY must be a single line: '<type> <base64>'."
  exit 1
fi

read -r key_type key_blob _ <<< "$key"
# ssh-rsa and ECDSA stay allowed so a host that still publishes those types
# (older OpenSSH, or a key rotated off ed25519) can be pinned without falling
# back to ssh-keyscan. Prefer ssh-ed25519 when the server has it.
if ! printf '%s' "$key_type" | grep -Eqx 'ssh-ed25519|ecdsa-sha2-nistp(256|384|521)|ssh-rsa' \
   || ! printf '%s' "$key_blob" | grep -Eqx '[A-Za-z0-9+/]+={0,2}'; then
  echo "::error::PRODUCTION_SSH_HOST_KEY is not a host key line ('<type> <base64>')."
  exit 1
fi

mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"
# Overwrite, not append: only the pinned key is trusted for this host.
printf '%s %s %s\n' "$SERVER_HOST" "$key_type" "$key_blob" > "$HOME/.ssh/known_hosts"
chmod 600 "$HOME/.ssh/known_hosts"
# One Host block replaces the repeated -o flags on every ssh/scp call.
# Both SSH jobs pass a single ssh-private-key to webfactory/ssh-agent, which
# loads the key into the agent and does not need extra ~/.ssh/config entries.
# Overwrite so a leftover config cannot weaken the pin.
cat > "$HOME/.ssh/config" <<EOF
Host *
  StrictHostKeyChecking yes
  UserKnownHostsFile "$HOME/.ssh/known_hosts"
EOF
chmod 600 "$HOME/.ssh/config"
# Fails on a malformed key; prints the fingerprint for the log.
# The grep above only checks shape; ssh-keygen -l is the real validator.
ssh-keygen -l -f "$HOME/.ssh/known_hosts"
