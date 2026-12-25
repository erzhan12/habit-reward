# Multi-stage Dockerfile for Habit Reward Bot (Simplified)
# Stage 1: Builder - Install dependencies
FROM python:3.13-slim AS builder

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Install uv for fast dependency management
RUN pip install --no-cache-dir uv

WORKDIR /app

# Copy dependency files
COPY pyproject.toml uv.lock ./

# Install the locked versions, the same ones CI tested. --locked fails the
# build if uv.lock does not match pyproject.toml.
RUN uv export --locked --no-dev --no-emit-project -o /tmp/requirements.txt && \
    uv pip install --system --no-cache -r /tmp/requirements.txt

# Precompile bytecode: the app user cannot write to site-packages, so otherwise
# every start of the container compiles all imported modules again. Skipped are
# the heavy dashboard-only packages, which the web app does not import.
RUN python -m compileall -q -j 0 \
    -x 'site-packages/(numpy|pandas|plotly|pyarrow|pydeck|streamlit)/' \
    /usr/local/lib/python3.13/site-packages

# Stage 2: Frontend - Build Vite assets
FROM node:22-slim AS frontend

WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit

COPY frontend/ ./
RUN npm run build

# Stage 3: Runtime - Minimal production image
FROM python:3.13-slim

# Install minimal runtime dependencies
RUN apt-get update && apt-get install -y \
    curl \
    && rm -rf /var/lib/apt/lists/*

# The official Python image ships the standard library without bytecode
RUN python -m compileall -q -j 0 -x 'site-packages/' /usr/local/lib/python3.13

# Create non-root user for security
RUN useradd -m -u 1000 -s /bin/bash botuser

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /usr/local/lib/python3.13/site-packages /usr/local/lib/python3.13/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy application code
COPY --chown=botuser:botuser src/ ./src/
COPY --chown=botuser:botuser manage.py asgi.py ./
RUN python -m compileall -q src manage.py asgi.py

# Copy built frontend assets from frontend stage
COPY --from=frontend --chown=botuser:botuser /app/frontend/dist ./frontend/dist/

# Copy entrypoint script
COPY --chown=botuser:botuser deployment/scripts/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

# Create directories with proper permissions
RUN mkdir -p /app/staticfiles /app/static-dist /app/data && \
    chown -R botuser:botuser /app/staticfiles /app/static-dist /app/data

# Switch to non-root user
USER botuser

# Collect static files now rather than on every start.
# /app/staticfiles is a bind mount in production, so the result is moved to
# /app/static-dist and the entrypoint copies it over. The key is a placeholder
# for this step only; it is not stored in the image environment.
RUN SECRET_KEY=build-only-placeholder-0123456789abcdefghijklmnopqrstuvwxyz \
    DATABASE_URL=sqlite:////tmp/build.sqlite3 \
    python manage.py collectstatic --noinput && \
    mv staticfiles/* static-dist/

# Expose port
EXPOSE 8000

# Healthcheck
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -f --max-time 5 http://localhost:8000/health || exit 1

# Entrypoint puts the static files in place
ENTRYPOINT ["/app/entrypoint.sh"]

# Default command: migrations, superuser, Telegram webhook, then Uvicorn (Django + FastAPI)
CMD ["python", "manage.py", "start_web", "--host", "0.0.0.0", "--port", "8000"]
