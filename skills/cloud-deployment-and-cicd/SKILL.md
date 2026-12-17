---
name: cloud-deployment-and-cicd
description: Engineering standards for CI/CD pipelines, Kubernetes/Helm manifests, Cloud Run deployments, zero-downtime rolling releases, blue-green strategies, environment parity, and automated rollback mechanisms. Use whenever designing, creating, refactoring, or reviewing CI/CD workflows (GitHub Actions, GitLab CI), deployment manifests, infrastructure-as-code, or operational release procedures.
---

# Cloud Deployment & CI/CD Standards

## 0. Precedence & 12-Factor Deployment Standards
1. The repo's existing CI/CD orchestration, target cloud providers (GCP, AWS, Azure), and deployment tools win.
2. **Strict Config-Code Separation**:
   - Store all environment-specific configs in environment variables or managed secret vaults.
   - Build an immutable release artifact once (tagged with the git commit SHA). The exact same image artifact must be promoted from Development -> Staging -> Production without rebuilding.
3. **Stateless & Discardable Workloads**:
   - Services must be stateless; persistent state belongs in databases or cloud storage.
   - Applications must start quickly and gracefully terminate upon receiving `SIGTERM`.

## 1. Automated CI/CD Pipeline Architecture
A production delivery pipeline must enforce a strict sequence of automated quality gates:

```
[Lint & Typecheck] ──> [Test Suite & Coverage] ──> [Security & CVE Scans]
                                                             │
[Post-Deploy Smoke Tests] <── [Zero-Downtime Rollout] <── [Build & Push OCI Image]
                                       ▲
                         [Pre-deploy DB Migration Job]
```

1. **Lint & Static Analysis**: Run linters (`ruff`, `eslint`), formatters, and static type checks (`mypy`, `tsc`) in parallel.
2. **Automated Testing**: Run unit and integration tests with coverage reporting. Fail the pipeline if tests fail or coverage decreases.
3. **Security & Vulnerability Audits**:
   - SAST and secret scanning (`gitleaks`, `bandit`).
   - Container image vulnerability scanning (`trivy image --exit-code 1 --severity HIGH,CRITICAL`).
4. **Build & Registry Push**: Build container using cache mounts; tag with both git SHA (`sha-${GITHUB_SHA::7}`) and semantic version if on a release tag.
5. **Database Migration Job**: Run schema migrations as an isolated pre-deployment job (Kubernetes Job or Cloud Run Job) before rolling out application pods.
6. **Deploy to Target**: Execute zero-downtime rolling update or blue-green switch.
7. **Automated Verification**: Run smoke tests and monitor application error rates for 5 minutes post-deployment.

## 2. Zero-Downtime Deployment Strategies
- **Kubernetes Rolling Update**:
  - Configure `maxUnavailable: 0` and `maxSurge: 25%` to guarantee capacity is never reduced during rollout:
    ```yaml
    strategy:
      type: RollingUpdate
      rollingUpdate:
        maxSurge: 25%
        maxUnavailable: 0
    ```
- **Blue-Green Deployments**:
  - Deploy new version (Green) alongside current active version (Blue).
  - Verify Green with private smoke tests.
  - Switch router / ingress traffic to Green. Retain Blue for rapid rollback if unexpected errors emerge.
- **Graceful Termination & Shutdown Lifecycle**:
  - Set `terminationGracePeriodSeconds: 60` in pod specifications.
  - Implement a `preStop` hook if the application needs extra time to deregister from service meshes or load balancers before receiving `SIGTERM`:
    ```yaml
    lifecycle:
      preStop:
        exec:
          command: ["/bin/sleep", "5"]
    ```

## 3. Kubernetes Production Manifest Standards
- **Explicit Resource Requests & Limits**:
  - Every container must define `requests` (for scheduling) and `limits` (to prevent node resource starvation):
    ```yaml
    resources:
      requests:
        cpu: "250m"
        memory: "512Mi"
      limits:
        memory: "1Gi"
    ```
  - Avoid setting hard CPU limits if latency throttling is a risk; always set memory limits to guard against memory leaks.
- **Health Probes**:
  - **`startupProbe`**: Prevents orchestrator from killing slow-starting applications before initialization completes.
  - **`livenessProbe`**: Detects unrecoverable deadlocks and restarts the container.
  - **`readinessProbe`**: Controls whether the pod receives incoming network traffic. Must verify database/dependency connectivity.
- **Pod Disruption Budget (PDB)**:
  - Protect workloads against voluntary disruptions (node drains, cluster upgrades):
    ```yaml
    apiVersion: policy/v1
    kind: PodDisruptionBudget
    metadata:
      name: app-pdb
    spec:
      minAvailable: 1
      selector:
        matchLabels:
          app: backend
    ```
- **Hardened Security Context**:
  ```yaml
  securityContext:
    runAsNonRoot: true
    runAsUser: 10001
    allowPrivilegeEscalation: false
    readOnlyRootFilesystem: true
    capabilities:
      drop:
        - ALL
  ```

## 4. Database Migrations in Release Workflows
- **Never Run Migrations Inside Application Pod Startup**:
  - Running migrations in `app/main.py` causes race conditions and deadlocks when multiple replicas start simultaneously.
  - Always run migrations in a dedicated one-off Kubernetes `Job` or CI deployment step before updating the `Deployment` image.
- **Backward Compatibility**: Migrations must follow the expand-contract pattern (see `database-design-and-migrations`). The previous application version must continue running without errors while the migration executes.

## 5. Automated Rollback & Observability
- Post-deployment health verification:
  - Check error rate metrics (5xx percentage), latency percentiles (p95, p99), and container restart counts for 10 minutes following rollout.
  - If error rates exceed threshold (e.g. > 1% 5xx) or readiness probes fail, trigger automated rollback (`kubectl rollout undo deployment/<name>`).

## 6. Production GitHub Actions CI/CD Workflow Template
```yaml
name: CI/CD Pipeline

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  lint-and-test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: "pip"
      - run: pip install ruff mypy pytest pytest-cov
      - run: ruff check .
      - run: ruff format --check .
      - run: mypy .
      - run: pytest --cov=src --cov-fail-under=85

  security-scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: aquasecurity/trivy-action@master
        with:
          scan-type: "fs"
          ignore-unfixed: true
          severity: "HIGH,CRITICAL"

  deploy-staging:
    needs: [lint-and-test, security-scan]
    if: github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    environment: staging
    steps:
      - uses: actions/checkout@v4
      # Run pre-deploy migration job then update deployment
      - name: Run Database Migrations
        run: echo "Running migrations via deployment job"
      - name: Deploy Staging
        run: echo "Deploying image sha-${{ github.sha }} to Staging"
```

## 7. Done Checklist
- [ ] Pipeline runs static analysis, type checking, and tests with coverage thresholds.
- [ ] Automated security and container CVE scanning enforced before deployment.
- [ ] Immutable container images tagged with git commit SHA.
- [ ] Database migrations execute in an isolated pre-deploy job, not during pod boot.
- [ ] Kubernetes manifests define explicit resource requests/limits, PDB, and non-root securityContext.
- [ ] Liveness, readiness, and startup probes configured with realistic thresholds.
- [ ] Zero-downtime rolling update strategy configured (`maxUnavailable: 0`).
- [ ] Health verification and automated rollback procedures documented and tested.
