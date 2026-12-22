#!/usr/bin/env bash
# Keep the running habit-reward image plus the newest others as rollback
# targets, and remove older ones (YER-241). Runs on the server after a healthy
# deploy; other projects' images on the shared droplet are never listed.
#
# Only deploy tags are candidates: a full commit SHA, or the :latest that
# deploys used before SHA tags. Any other tag (e.g. :backup) is left alone.
#
# Usage: prune-images.sh [keep]   (default 3, counting the running image)
set -euo pipefail

keep=${1:-3}
if ! [[ "$keep" =~ ^[1-9][0-9]*$ ]]; then
  echo "ERROR: keep must be a positive integer, got '$keep'" >&2
  exit 2
fi

# Fails when the container is missing: without it we cannot tell what is in use.
current=$(docker inspect --type container --format '{{.Config.Image}}' habit_reward_web)
repo=${current%:*}

# The build label, not .Created: a build served fully from cache (e.g. a
# docs-only commit) keeps the .Created of the earlier image.
created_format='{{or (index .Config.Labels "org.opencontainers.image.created") .Created}}'

inventory=""
refs=$(docker image ls --filter "reference=$repo" --format '{{.Repository}}:{{.Tag}}')
for ref in $refs; do
  [ "$ref" != "$current" ] || continue
  [[ "${ref##*:}" =~ ^([0-9a-f]{40}|latest)$ ]] || continue
  created=$(docker image inspect --format "$created_format" "$ref")
  inventory+="$created $ref"$'\n'
done

echo "Running: $current"
position=1
while read -r created ref; do
  [ -n "$ref" ] || continue
  position=$((position + 1))
  if [ "$position" -le "$keep" ]; then
    echo "Keeping for rollback: $ref ($created)"
  else
    echo "Removing: $ref ($created)"
    docker rmi "$ref" || echo "kept $ref (in use or already removed)"
  fi
done < <(printf '%s' "$inventory" | LC_ALL=C sort -r)
