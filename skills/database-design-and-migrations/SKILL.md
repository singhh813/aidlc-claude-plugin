---
name: database-design-and-migrations
description: Rules, schema architecture standards, zero-downtime migration patterns, indexing strategies, and concurrency controls for PostgreSQL and MySQL relational databases. Use whenever designing database tables, defining relationships, writing Alembic or Django migrations, optimizing slow queries, adding indexes, or configuring transaction isolation.
---

# Database Design & Migrations Rules

## 0. Precedence & Schema Principles
1. The repo's existing database conventions, naming, and migration tools (Alembic, Django migrations, Flyway, Prisma) win. Inspect existing migrations before writing DDL.
2. Design schemas in Third Normal Form (3NF) for transactional (OLTP) systems. Denormalize only when supported by measured query latency benchmarks under production load.
3. **Primary Key Strategy**:
   - Prefer **UUIDv7** (time-ordered, index-friendly, collision-free across distributed systems) or `BIGINT GENERATED ALWAYS AS IDENTITY`.
   - Avoid random UUIDv4 as primary keys on high-insert tables; random keys cause severe B-tree page fragmentation and cache eviction.
4. **Data Types & Integrity**:
   - Timestamps: Always use `TIMESTAMP WITH TIME ZONE` (TIMESTAMPTZ) stored in UTC. Include `created_at` and `updated_at`.
   - Money & Currency: Use `NUMERIC(18, 4)` or integer minor units (cents), never `FLOAT` or `DOUBLE`.
   - Strings: Use `VARCHAR(n)` with meaningful upper limits or `TEXT` with a `CHECK` constraint.
   - Enums: Prefer lookup tables or database `CHECK (status IN ('draft', 'published', 'archived'))` over native database enum types (which complicate DDL alterations in PostgreSQL).
   - Foreign Keys: Explicitly define `ON DELETE RESTRICT` (prevent accidental cascade destruction) or `ON DELETE CASCADE` only where child lifecycle is strictly owned by the parent.

## 1. Indexing Strategy
- **Index Selectivity**: Index columns with high cardinality that appear frequently in `WHERE`, `JOIN ... ON`, and `ORDER BY` clauses.
- **Composite Indexes**: The leftmost prefix rule applies. Order columns:
  1. Equality filter columns first (`tenant_id = ?`, `status = ?`)
  2. Range filter or sort columns second (`created_at > ?`, `ORDER BY created_at DESC`)
- **Partial / Filtered Indexes**: Save index storage and write overhead by indexing only relevant subsets:
  ```sql
  CREATE INDEX idx_orders_pending ON orders (user_id, created_at)
  WHERE status = 'PENDING';
  ```
- **Covering Indexes**: Use `INCLUDE` to satisfy read queries directly from index leaf pages (Index-Only Scan) without widening the B-tree search key:
  ```sql
  CREATE INDEX idx_users_lookup ON users (email) INCLUDE (id, full_name, is_active);
  ```
- **Unused & Duplicate Indexes**: Never create an index on `(a)` if an index on `(a, b)` already exists. Every index degrades `INSERT`, `UPDATE`, and `DELETE` throughput.
- **Execution Plan Verification**: Validate query plans with `EXPLAIN (ANALYZE, BUFFERS)` to verify index utilization and eliminate sequential table scans.

## 2. Zero-Downtime Safe Migrations (The Expand-Contract Pattern)
Every migration in a continuous delivery pipeline must be backward-compatible with the currently running application version. Never deploy breaking schema changes and new application code simultaneously.

### The 4-Phase Migration Lifecycle:
1. **Expand (Phase 1)**:
   - Add new columns as **nullable** (`NULL`) or with a default value.
   - Deploy code that begins writing to both old and new columns, but continues reading from the old column.
2. **Backfill (Phase 2)**:
   - Execute an asynchronous background backfill script in small batches (e.g., 500-1000 rows with a sleep interval) to copy historical data from old to new columns without table lock spikes.
3. **Switch (Phase 3)**:
   - Deploy application update that switches reads and writes exclusively to the new column.
4. **Contract (Phase 4)**:
   - Remove references to the old column in application code.
   - Drop the deprecated column in a subsequent release.

### PostgreSQL Production Guardrails:
- **Lock Timeouts**: Always set a strict lock timeout before running DDL in production to prevent queued DDL from blocking all application queries:
  ```sql
  SET lock_timeout = '3s';
  SET statement_timeout = '30s';
  ```
- **Concurrent Index Creation**: In PostgreSQL, never use blocking `CREATE INDEX`. Always execute:
  ```sql
  CREATE INDEX CONCURRENTLY idx_orders_customer_id ON orders (customer_id);
  ```
  *(Note: In Alembic or Django, disable transaction wrapping for concurrent index operations).*
- **Adding Constraints**: Add constraints safely without full table locks using `NOT VALID`, then validate in a second statement:
  ```sql
  ALTER TABLE users ADD CONSTRAINT chk_users_age CHECK (age >= 18) NOT VALID;
  ALTER TABLE users VALIDATE CONSTRAINT chk_users_age;
  ```

## 3. Concurrency, Locking & Isolation
- **Transaction Scope**: Keep transactions as brief as possible. Acquire locks as late as possible and release immediately on commit.
- **Pessimistic Row Locking**:
  - Use `SELECT ... FOR UPDATE` when reading rows that will be mutated within the same transaction.
  - Use `SELECT ... FOR UPDATE SKIP LOCKED` for task queues and job processing to allow concurrent workers to dequeue independent rows without contention.
  - Use `SELECT ... FOR UPDATE NOWAIT` to fail fast and return a `409 Conflict` instead of queueing.
- **Deadlock Prevention**:
  - Always acquire locks on multiple rows or tables in a consistent, deterministic order (e.g. ascending order of IDs: `account_ids.sort()`).
- **Optimistic Locking**:
  - For low-contention entities, use a `version` integer column:
    ```sql
    UPDATE documents SET content = :new_content, version = version + 1
    WHERE id = :id AND version = :current_version;
    ```
    If rows affected is 0, raise a concurrency conflict.

## 4. Soft Deletes & Unique Constraints
- When using soft deletion (`deleted_at TIMESTAMP WITH TIME ZONE NULL`):
  - Standard `UNIQUE (email)` constraints will fail when a user is soft-deleted and re-registers.
  - Fix using partial unique indexes:
    ```sql
    CREATE UNIQUE INDEX uq_users_active_email ON users (email)
    WHERE deleted_at IS NULL;
    ```

## 5. Done Checklist
- [ ] Schema adheres to 3NF standards with explicit primary keys and UTC timestamps.
- [ ] Foreign keys have explicit `ON DELETE` clauses.
- [ ] Indexes defined for query patterns; composite indexes follow the leftmost prefix rule.
- [ ] Migrations are non-blocking and fully backward-compatible with running code.
- [ ] Index creation uses `CONCURRENTLY` where supported.
- [ ] DDL scripts set `lock_timeout` to prevent blocking production connection pools.
- [ ] Multi-row updates enforce consistent ordering to eliminate deadlock conditions.
- [ ] Query plans verified via `EXPLAIN (ANALYZE, BUFFERS)` with no unintentional sequential scans.
