---
name: django-development
description: Rules, architecture patterns, and optimization practices for building production-grade Django, Django REST Framework (DRF), and Django Ninja services in Python. Use whenever designing, implementing, refactoring, or reviewing Django apps, models, migrations, ORM queries, serializers, authentication, permissions, middleware, Celery tasks, or settings.
---

# Django Development Rules

## 0. Precedence & Architecture
1. The repo's existing layout, naming, error and dependency patterns win. Read two neighbouring files before writing code. Do not restructure existing modules.
2. For new applications or services, follow the **Service & Selector Pattern** to decouple business logic from HTTP views and models:
   - `config/` (or `project/`): Settings modularized (`base.py`, `local.py`, `production.py`), ASGI/WSGI, root `urls.py`.
   - `apps/<domain>/`:
     - `models.py`: Database entities, explicit `db_table`, fields, indexes, constraints only. No heavy business logic.
     - `services.py`: Write operations, transactions, business logic, side-effects, external integrations.
     - `selectors.py`: Read-only queries, optimizations (`select_related`, `prefetch_related`), filtering, aggregations.
     - `views.py` / `api.py`: HTTP entry points, request parsing, calling services/selectors, response formatting.
     - `serializers.py` (DRF) or `schemas.py` (Django Ninja / Pydantic): Request/response validation and serialization.
     - `tasks.py`: Background jobs (Celery / Django-Q).
     - `tests/`: Automated test suite for the app.

## 1. Code & Typing Rules
- Type hints on all functions and methods; code must pass `mypy` with `django-stubs` and `ruff`. No untyped `# type: ignore` without an explicit error code and justification.
- Function names start with an action verb (`create_invoice`, `get_active_tenants`). Functions under 50 lines, max nesting depth 3.
- Use explicit TypedDicts, dataclasses, or Pydantic models for complex data transfer across service boundaries rather than raw unstructured `dict`.
- Catch specific exceptions around minimal scopes. Never bare `except: pass` or broad `except Exception:` unless logging with stack trace and re-raising.

## 2. Django ORM & Query Performance
- **Eliminate N+1 Queries**:
  - Always use `select_related()` for single-valued relationships (`ForeignKey`, `OneToOneField`).
  - Always use `prefetch_related()` (or custom `Prefetch` objects with scoped querysets) for multi-valued relationships (`ManyToManyField`, reverse `ForeignKey`).
- **Query Efficiency**:
  - Never use `len(queryset)` to check existence or count; use `.exists()` or `.count()` which execute lightweight SQL queries.
  - Use `.only("field1", "field2")` or `.defer("heavy_field")` when reading from wide tables with large `TextField` or `JSONField` columns.
  - Use `.iterator(chunk_size=1000)` when streaming or processing large datasets to prevent loading entire querysets into application memory.
- **Bulk Operations**:
  - Use `Model.objects.bulk_create(instances, batch_size=500)` for inserts.
  - Use `Model.objects.bulk_update(instances, fields=["status", "updated_at"], batch_size=500)` for multi-record updates instead of saving in loops.
- **Database Indexes**:
  - Add explicit indexes via `Meta.indexes = [models.Index(fields=["owner", "status"])]` for fields used in filters, joins, or sorting.
  - Define `unique_together` or modern `models.UniqueConstraint(fields=[...], name="...")` to enforce database-level integrity.

## 3. Safe Transactions & Concurrency
- Wrap multi-step mutations in `with transaction.atomic():`.
- For concurrent row modifications (e.g., inventory deduction, order state transition, balance update), lock rows using `.select_for_update()`:
  ```python
  with transaction.atomic():
      account = Account.objects.select_for_update().get(id=account_id)
      account.balance -= amount
      account.save(update_fields=["balance", "updated_at"])
  ```
- **Never perform network calls inside transactions**: External HTTP calls, email sending, third-party API requests, or file uploads must happen outside `transaction.atomic()` to prevent holding database connection locks.
- **Post-commit hooks**: Use `transaction.on_commit(lambda: task.delay(order.id))` to ensure background tasks are only triggered when the database transaction successfully commits.

## 4. Migrations & Zero-Downtime Schema Evolution
- All database modifications must be managed via migrations. Never modify the database schema directly or run ad-hoc DDL in production.
- **Backward-Compatible Migrations**:
  - When adding a column to an existing table, ensure it is nullable (`null=True`) or provides a default (`default=...`) that does not lock the table.
  - Renaming a column requires a multi-step release:
    1. Add the new column with a data migration copying values.
    2. Update application code to dual-write to both old and new columns.
    3. Backfill missing data and switch reads to the new column.
    4. Remove writes to the old column and drop the old column in a subsequent release.
- In PostgreSQL, create large indexes concurrently using `from django.contrib.postgres.operations import AddIndexConcurrently` with `atomic = False` in the migration.
- Verify migrations in CI using: `python manage.py makemigrations --check --dry-run`.

## 5. APIs: DRF & Django Ninja
- **Django REST Framework (DRF)**:
  - Never use `fields = '__all__'` in `ModelSerializer`. Explicitly enumerate fields to prevent unintended attribute exposure.
  - Enforce permissions: always declare `permission_classes = [IsAuthenticated]`. For object-level operations, implement and invoke `self.check_object_permissions(request, obj)`.
  - Always enforce pagination (`PageNumberPagination` or `CursorPagination` for real-time/large datasets).
  - Use `django-filter` with an explicit `filterset_fields` or `FilterSet` class rather than constructing unvalidated query filters.
- **Django Ninja**:
  - Define input and output schemas using Pydantic v2 `Schema`.
  - Use `AuthBearer` dependencies for token validation.
  - Handle domain errors using `@api.exception_handler(DomainError)`.

## 6. Background Tasks (Celery / Django-Q)
- Pass primitive IDs (`order_id: str`), never serialized Django model instances, as task arguments. The task must re-fetch fresh state from the database.
- Tasks must be idempotent: safely re-runnable if an execution retry occurs.
- Set retry limits and exponential backoff (`autoretry_for=(TransientError,), retry_backoff=True, max_retries=3`).

## 7. Security (Mandatory Check on Every Endpoint)
- **Authorization & Multi-Tenancy**: Filter queries by the authenticated user's organization or tenant ID (`WHERE tenant_id = request.user.tenant_id`). Never rely solely on an entity ID passed in URL paths or request payloads.
- **Secrets Management**: Read all configuration (`SECRET_KEY`, database credentials, API keys) from environment variables using `django-environ` or `pydantic-settings`. Never commit default secret keys.
- **Hardened Settings**:
  - `DEBUG = False` in production.
  - `SECURE_SSL_REDIRECT = True`
  - `SESSION_COOKIE_SECURE = True`, `CSRF_COOKIE_SECURE = True`
  - `SESSION_COOKIE_HTTPONLY = True`
  - `SECURE_HSTS_SECONDS = 31536000`, `SECURE_HSTS_INCLUDE_SUBDOMAINS = True`
  - `SECURE_CONTENT_TYPE_NOSNIFF = True`, `X_FRAME_OPTIONS = "DENY"`
- **Injection Protection**: Use ORM methods. If raw SQL is strictly required, always use parameterized queries with `raw(sql, params=[...])` or `cursor.execute(sql, [param])`. Never format or interpolate strings into SQL.

## 8. Testing Standards
- Use `pytest` with `pytest-django`:
  - Mark database tests with `@pytest.mark.django_db`.
  - Use `factory_boy` for model fixtures instead of static database fixtures.
  - Test permission boundaries: unauthenticated (401), unauthorized/wrong role (403), cross-tenant access attempts (404/403).
  - Mock external HTTP boundaries using `respx` or `responses`.

## 9. Done Checklist
- [ ] Conforms to repository conventions and module boundaries.
- [ ] No N+1 queries (`select_related` and `prefetch_related` applied on queries).
- [ ] Multi-tenant / ownership filtering enforced in queries (`WHERE owner_id = user.id`).
- [ ] Transactions wrapped safely (`transaction.atomic()` with no network calls inside).
- [ ] Post-commit tasks triggered via `transaction.on_commit()`.
- [ ] Migrations are non-blocking, reversible, and pass `makemigrations --check --dry-run`.
- [ ] `ruff check`, `ruff format`, and `mypy` pass clean.
- [ ] Automated tests added for happy path, validation errors, and authorization boundaries.

```python
# Pattern: Selector + Service + DRF API View with Ownership & Transaction
# apps/orders/selectors.py
from apps.orders.models import Order


def get_user_order(*, order_id: int, user_id: int) -> Order:
    return (
        Order.objects.select_related("customer")
        .prefetch_related("items__product")
        .get(id=order_id, customer_id=user_id)
    )


# apps/orders/services.py
from django.db import transaction
from apps.orders.models import Order
from apps.orders.tasks import send_order_cancellation_email


def cancel_order(*, order: Order, reason: str) -> Order:
    with transaction.atomic():
        locked_order = Order.objects.select_for_update().get(id=order.id)
        locked_order.status = Order.Status.CANCELLED
        locked_order.cancellation_reason = reason
        locked_order.save(update_fields=["status", "cancellation_reason", "updated_at"])

        # Safe trigger after database commit
        transaction.on_commit(lambda: send_order_cancellation_email.delay(locked_order.id))
    return locked_order
```
