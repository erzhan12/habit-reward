# Development Workflows

## Run
```bash
uvicorn asgi:app --reload --port 8000   # Django + FastAPI (web + API)
uv run python src/bot/main.py           # Telegram bot
```

## Lint
```bash
uv run ruff check src/ tests/           # Check (same scope as CI)
uv run ruff check src/ tests/ --fix     # Auto-fix
```

Rules are pinned in `pyproject.toml` (`[tool.ruff.lint] select`); `make lint` and CI
(`.github/workflows/ci.yml`, every PR and the deploy test gate) use the same config.

## Before committing
Run tests → self-review → fix → re-run → repeat until clean. Common issues:
unused imports, ambiguous variable names (`l`, `O`, `I`), PEP 8 whitespace. Background agents
copy-paste full import blocks, so always review their changes for unused imports.

## Test
```bash
uv run pytest tests/ -v                         # All tests
uv run pytest tests/test_file.py -v              # Specific file
uv run pytest --cov=src tests/                   # Coverage
uv run pytest tests/ -v -m "not local_only"      # CI mode
```

## Frontend
```bash
cd frontend && npm run dev              # Dev server
cd frontend && npm run build            # Production build
cd frontend && npx vitest               # Frontend tests
```
