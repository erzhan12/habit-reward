#!/bin/bash
set -e

# Static files are collected and compressed when the image is built. Replace the
# content of the bind-mounted directory, which Caddy and WhiteNoise serve from.
echo "Copying static files..."
find /app/staticfiles -mindepth 1 -delete
cp -R /app/static-dist/. /app/staticfiles/

echo "Starting application..."
exec "$@"
