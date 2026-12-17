---
name: fastapi-development
description: Rules and patterns for building production-grade FastAPI services in Python. Use whenever designing, implementing, refactoring, or reviewing FastAPI routers, Pydantic v2 schemas, dependency injection, async SQLAlchemy access, error handling, auth, or app lifespan.
---

# FastAPI Development Rules

## 0. Precedence & Architecture
1. The repo's existing layout, naming, error and dependency patterns win. Read two neighbouring files before writing code. Do not restructure existing modules.
2. Use the layered architecture below for new services or components:
   - `app/main.py`: App factory, middleware, lifespan handler, route registration.
   - `app/settings.py`: `pydantic-settings` BaseSettings model reading environment variables.
   - `app/routers/`: HTTP transport layer only. Parses request, calls services, sets HTTP status code and response model.
   - `app/services/`: Pure business logic, unit-of-work management, orchestrates repositories and external services.
   - `app/repositories/`: Database queries, SQLAlchemy async statements, domain model mappings.
   - `app/schemas/`: Pydantic v2 request, response, and domain models.
   - `app/models/`: SQLAlchemy 2.0 declarative database models.
   - `app/dependencies/`: Reusable dependency injection providers (`get_db`, `get_current_user`, `get_settings`).

## 1. Code Rules & Strict Typing
- Type hints on every function and method; code must pass `mypy` (strict mode if enabled) and `ruff`. No `# type: ignore` or `# noqa` without a specific rule code and documented rationale.
- Function names start with an action word (`create_item`, `fetch_user`, `verify_credentials`). Max line length is the repo's setting (120 standard). Functions under 50 lines, nesting depth 3 or less, no nested function definitions.
- Use typed models, not raw `dict`, in signatures and returns. Use `data["key"]`, not `.get()`, when a key must exist. No `getattr`/`hasattr` on typed objects.
- Catch one specific exception around one line. No bare `except: pass`. Check `asyncio.gather` results (`return_exceptions=True` then inspect each return value).
- No global mutable state, no mutable default arguments (`[]` or `{}`), no speculative abstraction (extract reusable helpers on the third duplicate use).

## 2. Schemas (Pydantic v2)
- Separate `Create`, `Update`, and `Read` models. Never return an ORM model directly: set `response_model` on routers and use `ConfigDict(from_attributes=True)`.
- Use `ConfigDict`, `@field_validator(mode="before"|"after")`, `@model_validator(mode="after")`, and `Field(min_length=..., ge=..., description=...)`.
- Validate all incoming external data (HTTP client payloads, webhook bodies, DB JSON fields) with Pydantic before use.
- Never include sensitive fields (passwords, tokens, API keys, PHI/PII) in response models, log outputs, or error payloads.

## 3. Async Execution Standards
- `async def` routes must only execute non-blocking, awaited I/O.
- Any blocking operation (synchronous database drivers, `requests`, file system I/O, heavy CPU processing) must either:
  - Be defined in a synchronous `def` route (which FastAPI automatically offloads to a thread pool), OR
  - Be explicitly dispatched using `await anyio.to_thread.run_sync(blocking_func, *args)`.
- Never use `time.sleep()` or synchronous `requests` inside an `async def`. Use `asyncio.sleep()` and `httpx.AsyncClient`.
- Avoid unbounded background tasks: use FastAPI `BackgroundTasks` only for lightweight non-critical tasks (e.g., metric dispatch). Use persistent task queues (Celery, ARQ, SAQ) for reliable, durable background work.

## 4. Dependencies & Resource Lifecycle
- Use `Annotated[T, Depends(...)]` type aliases for clean, DRY router signatures.
- Database session dependency lifecycle:
  ```python
  async def get_db_session() -> AsyncIterator[AsyncSession]:
      async with async_session_factory() as session:
          try:
              yield session
          except Exception:
              await session.rollback()
              raise
  ```
- Commit transactions in the service layer or unit of work, not indiscriminately inside a generic dependency teardown.
- Always load SQLAlchemy relationships explicitly using `selectinload` or `joinedload` to prevent runtime `MissingGreenlet` errors in async execution.

## 5. Structured Error Handling
- Raise domain exceptions in services (`EntityNotFoundError`, `ConflictError`, `InsufficientPermissionsError`).
- Map domain exceptions to standard HTTP responses in a centralized exception handler registered on `app`.
- Return a consistent error envelope across all endpoints (e.g. `{"error": {"code": "NOT_FOUND", "message": "Item does not exist", "details": []}}`).
- Error messages must never leak internal database details, SQL statements, raw stack traces, or credentials.
- Set explicit HTTP status codes: `201 Created`, `204 No Content`, `400 Bad Request`, `401 Unauthorized`, `403 Forbidden`, `404 Not Found`, `409 Conflict`, `422 Unprocessable Entity`.

## 6. Security (Mandatory Check on Every Endpoint)
- Authenticate via dependency (`Annotated[User, Depends(get_current_active_user)]`).
- Check authorization **and ownership/tenant boundary** directly in the query (`WHERE owner_id = :user_id`), not solely by role. An unauthorized user attempting to access another tenant's resource must receive `404 Not Found` (or `403 Forbidden` if existence may be acknowledged).
- Parameterized queries only. Never construct SQL via string formatting, interpolation, or concatenation.
- Configure CORS with explicit, trusted origin lists. Never use `allow_origins=["*"]` when `allow_credentials=True`.
- Enforce pagination on all list endpoints (require `limit` with a strict upper bound, and `offset` or cursor pagination).
- Implement rate limiting on sensitive routes (auth, password reset, payment processing) using Redis token buckets or `slowapi`.

## 7. Database Migrations
- Schema changes must be defined in version-controlled Alembic migrations. Never call `Base.metadata.create_all()` in production code.
- Migrations must be non-blocking and safe to run in a continuous delivery pipeline while the previous version of the service is still active.

## 8. App Lifespan & Health Probes
- Manage resources (connection pools, HTTP clients, caches) within an `@asynccontextmanager` `lifespan` handler and attach them to `app.state`. Gracefully close pools on shutdown.
- Expose standardized health probes:
  - `/health/live`: Fast liveness probe (verifies process is running).
  - `/health/ready`: Readiness probe (checks database connection pool and required backing services).

## 9. Done Checklist
- [ ] Matches repository architecture and naming conventions.
- [ ] `ruff format`, `ruff check`, and `mypy` pass cleanly with zero errors.
- [ ] Every endpoint declares `response_model`, explicit status codes, and input validation schemas.
- [ ] Auth and tenant/owner boundary checks verified in every query.
- [ ] No blocking I/O calls inside `async def` routes.
- [ ] Centralized error handling returns consistent, sanitized error responses.
- [ ] Automated tests cover happy paths, validation errors (422), auth boundaries (401/403), and missing resources (404).

```python
# Pattern: Annotated Dependency + Service Layer + Explicit Response Model
from typing import Annotated
from fastapi import APIRouter, Depends, status
from app.dependencies.auth import get_current_user
from app.dependencies.services import get_order_service
from app.schemas.orders import OrderCreate, OrderRead
from app.services.orders import OrderService
from app.models.user import User

router = APIRouter(prefix="/orders", tags=["orders"])

CurrentUser = Annotated[User, Depends(get_current_user)]
OrderServiceDep = Annotated[OrderService, Depends(get_order_service)]


@router.post("", response_model=OrderRead, status_code=status.HTTP_201_CREATED)
async def create_order(
    payload: OrderCreate,
    user: CurrentUser,
    service: OrderServiceDep,
) -> OrderRead:
    return await service.create_order(owner_id=user.id, data=payload)


@router.get("/{order_id}", response_model=OrderRead)
async def get_order(
    order_id: int,
    user: CurrentUser,
    service: OrderServiceDep,
) -> OrderRead:
    return await service.get_order(order_id=order_id, owner_id=user.id)
```
