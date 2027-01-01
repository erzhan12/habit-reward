---
paths:
  - "tests/**"
  - "frontend/tests/**"
---

# Testing Rules

## Python tests

**Bot handler tests**: Use `@patch` to mock repositories, `AsyncMock` for `reply_text`, `Mock(spec=Update)`.

**`@pytest.mark.local_only`**: Complex/long-running tests skipped in CI.

- **Test assertions**: Assert against exact `msg()` constants, not loose substrings
- **DB-backed tests**: For critical query filters, write DB-backed integration tests alongside unit tests (mocked repos can't verify actual filtering)
