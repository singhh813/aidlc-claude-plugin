---
name: container-and-docker
description: Production containerization standards, multi-stage Dockerfile architecture, security hardening, build caching optimization, and image minimization. Use whenever creating, modifying, or auditing Dockerfiles, container configurations, .dockerignore files, compose files, or container security profiles.
---

# Container & Docker Production Rules

## 0. Precedence & Architecture
1. Existing repository container setups, base images, and orchestration configs take precedence. Follow neighbouring conventions unless fixing a security vulnerability or build anti-pattern.
2. **Multi-Stage Builds**:
   - Always split Dockerfiles into at least two stages:
     - **Builder stage**: Installs compilers, build tools (`gcc`, `build-essential`), dev dependencies, and builds wheels/bundles.
     - **Runner/Final stage**: Minimal clean runtime containing only production dependencies, application source, and runtime interpreter.
3. **Base Image Selection**:
   - Use official, actively maintained base images.
   - Pin specific major.minor versions with OS distribution: prefer `python:3.12-slim-bookworm` or `node:20-alpine` over generic tags.
   - **Never** use `:latest` or unversioned tags in production Dockerfiles.

## 1. Security Hardening & Non-Root Execution
- **Never Run as Root (UID 0)**:
  - Create a dedicated non-root system user and group with an explicit UID/GID $\ge 10000$:
    ```dockerfile
    RUN groupadd --gid 10001 appgroup && \
        useradd --uid 10001 --gid appgroup --shell /sbin/nologin --no-create-home appuser
    USER appuser:appgroup
    ```
- **Filesystem Permissions**:
  - Keep root filesystem read-only when deployed. Mount an ephemeral `tmpfs` volume at `/tmp` for temporary files.
  - Set ownership of the application directory before switching user:
    ```dockerfile
    WORKDIR /app
    COPY --chown=appuser:appgroup . /app
    ```
- **OS Package Cleanup**:
  - Install only necessary production runtime packages.
  - Disable install recommendations and clean cache lists in the same layer:
    ```dockerfile
    RUN apt-get update && \
        apt-get install -y --no-install-recommends curl libpq5 && \
        rm -rf /var/lib/apt/lists/*
    ```
- **Vulnerability Scanning**:
  - Images must pass container vulnerability scans (`trivy image`, `grype`, or `docker scout`) with zero unresolved HIGH or CRITICAL CVEs.

## 2. Build Cache & Layer Optimization
Order instructions from least frequently modified to most frequently modified:
1. System OS dependencies and build utilities.
2. Package manager configuration and dependency manifests (`pyproject.toml`, `poetry.lock`, `package.json`, `pnpm-lock.yaml`).
3. Dependency installation step (`pip install`, `pnpm install`).
4. Application source code copy (`COPY . /app`).

```dockerfile
# Optimal caching order
COPY pyproject.toml poetry.lock /app/
RUN poetry install --no-dev --no-root
COPY src/ /app/src/
```

## 3. Strict `.dockerignore`
Every Dockerfile must be accompanied by a comprehensive `.dockerignore` in the build context root. Prevent leaking secrets, local virtual environments, and build artifacts:
```gitignore
.git
.github
**/.pytest_cache
**/.ruff_cache
**/.mypy_cache
**/__pycache__
**/*.pyc
**/.env*
node_modules/
dist/
build/
tests/
docs/
*.md
Dockerfile*
.dockerignore
```

## 4. Signal Handling & Process Management
- **Always Use the Exec Form**:
  - Use JSON array syntax for `ENTRYPOINT` and `CMD`:
    ```dockerfile
    # Correct: JSON exec form (PID 1 receives SIGTERM)
    ENTRYPOINT ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
    ```
  - **Forbidden**: `ENTRYPOINT uvicorn app.main:app` (starts a shell `/bin/sh -c` as PID 1, which swallows `SIGTERM` signals and prevents graceful container termination).
- If the application spawns child processes or doesn't handle PID 1 zombie reaping, wrap it with `tini`:
  ```dockerfile
  RUN apt-get update && apt-get install -y --no-install-recommends tini && rm -rf /var/lib/apt/lists/*
  ENTRYPOINT ["/usr/bin/tini", "--"]
  CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
  ```

## 5. Health Checks
Configure an explicit `HEALTHCHECK` instruction to enable orchestrator and container runtime monitoring:
```dockerfile
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -f http://localhost:8000/health/live || exit 1
```

## 6. Production Multi-Stage Python Dockerfile Template
```dockerfile
# syntax=docker/dockerfile:1

# ----------------- Stage 1: Build Dependencies -----------------
FROM python:3.12-slim-bookworm AS builder

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

RUN apt-get update && \
    apt-get install -y --no-install-recommends build-essential libpq-dev && \
    rm -rf /var/lib/apt/lists/*

COPY pyproject.toml .
RUN python -m venv /opt/venv && \
    /opt/venv/bin/pip install --upgrade pip setuptools wheel && \
    /opt/venv/bin/pip install .

# ----------------- Stage 2: Final Production Runtime -----------
FROM python:3.12-slim-bookworm AS runner

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

RUN apt-get update && \
    apt-get install -y --no-install-recommends curl libpq5 && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd --gid 10001 appgroup && \
    useradd --uid 10001 --gid appgroup --shell /sbin/nologin --no-create-home appuser

COPY --from=builder /opt/venv /opt/venv
COPY --chown=appuser:appgroup src/ /app/src/

USER appuser:appgroup

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -f http://localhost:8000/health/live || exit 1

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

## 7. Done Checklist
- [ ] Multi-stage build isolates build tools from the final runtime image.
- [ ] Base image pinned to explicit version and OS distribution (no `:latest`).
- [ ] Process runs as non-root user (UID $\ge 10000$).
- [ ] Layer cache optimized (dependency manifests copied before source code).
- [ ] `.dockerignore` exists and excludes `.git`, `.env*`, tests, and local caches.
- [ ] `ENTRYPOINT` / `CMD` uses JSON exec array syntax for proper `SIGTERM` forwarding.
- [ ] Package managers configured with clean cache removal in the same layer.
- [ ] `HEALTHCHECK` defined and tested against liveness endpoint.
