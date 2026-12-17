---
name: software-testing
description: Testing rules for Python, FastAPI, and Django services. Use whenever writing, planning, debugging, or reviewing automated tests: pytest fixtures, httpx AsyncClient, pytest-django, dependency overrides, database isolation, slow database operation tests, concurrency & deadlock tests, mocking, parametrized cases, regression tests.
---

# Testing Rules & Verification Standards

## 0. Precedence and Execution Cost
- Match the repo's existing test layout, fixtures, and naming conventions first. Reuse existing `conftest.py` fixtures before writing new ones.
- **Fast feedback first**: Run the affected unit tests first (`pytest path/to/test_file.py -x -q`).
- Separate fast in-memory tests from slow database/integration suites using pytest markers (`-m "not slow"`).
- Read only the code under test and one sibling test file. Do not read the entire `tests/` tree.

## 1. Layout and Naming
- Mirror the source structure:
  - `app/services/users.py` → `tests/services/test_users.py`
  - `apps/orders/services.py` → `apps/orders/tests/test_services.py`
  - Dedicated slow/heavy integration suites: `tests/integration/` or `tests/db/`
- Name test functions descriptively: `test_<function>_<scenario>_<expected_result>`.
- Shared fixtures live in the root `conftest.py`; module-scoped fixtures live next to their tests. Default to `scope="function"`; widen only for measured speed gains (e.g., test database container initialization).

## 2. Pytest Configuration & Marker Categorization
Configure explicit markers to differentiate quick unit tests from slow database/integration tests:

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
addopts = "-ra --strict-markers --strict-config"
markers = [
    "slow: Marks tests that exceed 1s (deselect with '-m \"not slow\"')",
    "db: Marks tests requiring real database access or migrations",
    "concurrency: Marks stress, race-condition, and row-locking tests",
    "integration: Marks cross-service or end-to-end integration flows",
]
```

- With `asyncio_mode = "auto"`, write `async def test_...` with **no** manual `@pytest.mark.asyncio`.
- Use only declared markers. Do not use `time.sleep()`; poll async state or mock time.
- Identify bottleneck tests using `pytest --durations=10`.

## 3. Fast Tests vs. Slow Database Tests Execution Model
- **Developer Local Loop / Pre-commit**:
  ```bash
  # Runs fast unit tests, skips heavy DB and migration tests
  pytest -m "not slow" -q
  ```
- **Targeted Database Verification**:
  ```bash
  # Runs database-specific tests (including slow DB operations)
  pytest -m "db" -v
  ```
- **CI / Merge Gate**:
  ```bash
  # Runs complete test suite with coverage
  pytest --cov=src --cov-fail-under=85
  ```

## 4. Database Isolation & Transaction Rollbacks
- **FastAPI / SQLAlchemy**:
  - Guard destructive test setup: refuse to run unless the DB name ends in `_test` or points to a local container.
  - Isolate fast database tests using savepoints rolled back on teardown:
    ```python
    @pytest.fixture
    async def db_session(engine) -> AsyncIterator[AsyncSession]:
        async with engine.connect() as conn:
            trans = await conn.begin()
            session = AsyncSession(
                bind=conn,
                join_transaction_mode="create_savepoint",
                expire_on_commit=False,
            )
            yield session
            await session.close()
            await trans.rollback()
    ```
- **Django**:
  - `@pytest.mark.django_db` automatically runs tests within an atomic transaction rollback.
  - Use `factory_boy` factories to dynamically generate test model instances with sensible defaults.

## 5. Slow & Heavy Database Operation Testing
When testing operations that interact deeply with the database engine, mark them with `@pytest.mark.slow` and `@pytest.mark.db`.

### 5.1. Concurrency, Race Conditions & Row Locking
- Test that pessimistic locks (`select_for_update()`) and transaction isolation prevent lost updates or double-spend race conditions.
- **Django Concurrency**: Standard `@pytest.mark.django_db` uses a single transaction; concurrency testing requires real multi-connection commits:
  `@pytest.mark.django_db(transaction=True)`
- **SQLAlchemy Concurrency Pattern**:
  ```python
  @pytest.mark.slow
  @pytest.mark.db
  @pytest.mark.concurrency
  async def test_concurrent_balance_deductions_prevent_race_condition(db_session_factory):
      account_id = await create_test_account(initial_balance=100)
      
      # Simulate two concurrent transactions attempting to deduct 80 from 100
      async def attempt_deduction():
          async with db_session_factory() as session:
              service = AccountService(session)
              return await service.deduct_balance(account_id=account_id, amount=80)
      
      results = await asyncio.gather(attempt_deduction(), attempt_deduction(), return_exceptions=True)
      
      # Exactly one must succeed, the other must fail with InsufficientFunds or Conflict
      successes = [r for r in results if not isinstance(r, Exception)]
      failures = [r for r in results if isinstance(r, Exception)]
      assert len(successes) == 1
      assert len(failures) == 1
  ```

### 5.2. Database Migrations (Upgrade & Downgrade)
- Test that Alembic or Django migrations run cleanly forward and backward against a real database instance:
  ```python
  @pytest.mark.slow
  @pytest.mark.db
  def test_alembic_migrations_upgrade_and_downgrade(alembic_runner):
      # Test migration path forward to head
      alembic_runner.upgrade("head")
      # Test full reversal back to base
      alembic_runner.downgrade("base")
      # Ensure re-applying works idempotently
      alembic_runner.upgrade("head")
  ```

### 5.3. Bulk Operations & Large Dataset Ingestion
- Test `bulk_create` and `bulk_update` performance, memory consumption, and batching limits ($1000+$ records).
- Verify database query counts using `django-assert-num-queries` or SQLAlchemy event listeners:
  ```python
  @pytest.mark.slow
  @pytest.mark.db
  def test_bulk_order_processing_executes_constant_queries(db, django_assert_num_queries):
      orders = OrderFactory.create_batch(500)
      # Assert processing 500 orders executes a bounded number of queries (no N+1)
      with django_assert_num_queries(3):
          process_bulk_orders(orders)
  ```

### 5.4. Database Constraints & Cascades
- Test foreign key cascade or restrict rules (`ON DELETE RESTRICT` raises integrity errors).
- Test partial unique indexes (e.g. unique email only where `deleted_at IS NULL`).
- Test database-level check constraints (`CHECK (amount > 0)`).

## 6. API & Transport Tests
- **FastAPI / ASGI**:
  - Use `httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test")`.
  - Override dependencies with `app.dependency_overrides[...]`; clear overrides in fixture teardown.
- **Django / DRF**:
  - Use `pytest-django`'s `api_client` (DRF `APIClient`).
  - Authenticate using `client.force_authenticate(user=user)`.
- Assert payload structure and values: verify private fields (password hashes, secret tokens) are never leaked.

## 7. Mocking Standards
- Mock only boundaries you do not own: external third-party HTTP APIs, payment providers, message brokers, system clocks.
- Use `respx` for `httpx` HTTP mocking (`assert_all_called=True`) or `responses` for `requests`.
- Use `unittest.mock.patch` with `autospec=True` or `spec=` to catch signature drifts.
- **Never mock internal domain services or repositories in integration and database tests.**

## 8. What Every Feature Must Test
- **Happy Path**: Valid inputs yield expected status codes and payloads.
- **Edge & Boundary Conditions**: Max length strings, nullables, negative numbers, zero values.
- **Validation Errors**: Missing fields or bad formats yield `422 Unprocessable Entity` or `400 Bad Request`.
- **Authorization & Security (Mandatory)**:
  - Unauthenticated (no token): `401 Unauthorized`.
  - Insufficient role/permissions: `403 Forbidden`.
  - Cross-tenant / IDOR attempt (accessing another user's resource): `404 Not Found` or `403 Forbidden`.
- **Fault Handling**: Upstream network timeouts, database connection dropouts.
- Use `@pytest.mark.parametrize` with explicit `ids=` for clean table-driven test cases.

## 9. Bug Fixes & Regression Testing
Write the regression test first. Execute it and confirm it **fails** for the specific reported bug. Then implement the minimal surgical fix, and confirm the regression test passes.

## 10. Integrity Rules
- Never delete, skip (`@pytest.mark.skip`), `xfail`, or weaken an assertion to make a test suite pass.
- Tests must pass in any execution order and independently without shared mutable state.
- Coverage targets: 80% overall, 90% critical business paths, 100% security & auth logic.

## 11. Done Checklist
- [ ] Fast tests run in isolation with `pytest -m "not slow"`.
- [ ] Slow tests and database integration tests tagged with `@pytest.mark.slow` and `@pytest.mark.db`.
- [ ] Concurrency and locking tests verify race condition safety without deadlocks.
- [ ] Migration tests verify reversible schema upgrades and downgrades.
- [ ] Authorization boundaries covered (401, 403, and cross-tenant access).
- [ ] Database tests isolated with transaction rollbacks.
- [ ] `ruff check` and `mypy` pass clean on all test files.
- [ ] No unrelated tests edited or skipped.
