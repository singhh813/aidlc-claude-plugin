# AIDLC Claude Plugin

> **AI-Driven Development Life Cycle (AIDLC)** orchestrator and engineering skills suite: multi-agent staged workflows, architecture design, software testing, automated code reviews, PR publishing, and dev deployment verification.

---

## Install

```text
/plugin marketplace add <path-or-repo-of-this-plugin>
/plugin install aidlc@aidlc-marketplace
```

Python 3 must be on `PATH`: the gate hook runs as `python3` (falls back to `python`).

---

## Overview

The **AIDLC Plugin** coordinates a team of 13 specialized subagents through structured, gated software engineering phases. Rather than running a monolithic prompt, AIDLC enforces:

- **Isolated Context Windows**: Each subagent receives its own context, preventing token bloat and context poisoning.
- **Principle of Least Privilege**: Agents have strictly bounded tool access (e.g., reviewers cannot edit files; planners cannot run mutating shell commands).
- **Hard Gate Enforcement**: Mechanical sequencing enforced by a `PreToolUse` hook ([hooks/aidlc-gate-guard.py](hooks/aidlc-gate-guard.py)) backed by persistent state in `aidlc-docs/<feature-slug>/.gate-state.json`.
- **Independent LLM Review & Human Approval**: High-risk milestones require independent audit verdicts from `aidlc-reviewer` and explicit human sign-off before downstream stages unlock.

---

## Lifecycle Flow & Execution Sequence

![AIDLC Multi-Agent Workflow](docs/aidlc_agent_flow.svg)

Detailed flow, including the fast path, loops and stops:

```mermaid
flowchart TD
    Start(["Feature Request / Command"]) --> Small{"Small change?<br/>under 3 files, no DDL, no auth"}
    Small -- Yes --> FastPath(["Fast path: STANDALONE:dev<br/>edit, lint, unit tests. No scoper."])
    Small -- No --> Intake{"Jira Ticket Key?"}
    Intake -- Yes --> JF["Step -1: aidlc-jira-fetcher<br/><i>(restated request, slug)</i>"]
    Intake -- No --> SC["Step 0: aidlc-scoper<br/><i>(00-scope.md)</i>"]
    JF --> SC

    SC --> Classify{"Assessment in 00-scope.md"}
    Classify -- "Trivial" --> DirectDone(["Orchestrator does the work directly"])
    Classify -- "Lean" --> Architect
    Classify -- "Construction-only" --> ImpPlan
    Classify -- "Full" --> ReqAnalyst

    subgraph Phase1 ["Inception"]
        ReqAnalyst["Step 1.1: aidlc-requirements-analyst<br/><i>(01-requirements.md)</i>"] --> StoryWriter["Step 1.2: aidlc-story-writer<br/><i>(02-user-stories.md)</i>"]
        StoryWriter --> Architect["Step 1.3: aidlc-architect<br/><i>(03-design.md)</i>"]
    end

    subgraph Phase2 ["Construction"]
        Architect --> ImpPlan["Step 2.1: aidlc-implementer, plan<br/><i>(04-implementation-plan.md)</i>"]
        ImpPlan --> ImpCode["Step 2.2: aidlc-implementer, code<br/><i>(fresh agent, source changes)</i>"]
        ImpCode --> TestPlan["Step 2.3: aidlc-tester, plan<br/><i>(05-test-plan.md)</i>"]
        TestPlan --> TestRun["Step 2.4: aidlc-tester, run<br/><i>(fresh agent, test results)</i>"]
        TestRun --> TestOk{"Tests pass?"}
    end

    TestOk -- No --> StopTests(["Stop: human decides. No PR."])

    subgraph Phase3 ["Delivery & Verification"]
        TestOk -- Yes --> PRPlan["Step 2.5: aidlc-pr-publisher<br/><i>(06-pr-plan.md, then PR after approval)</i>"]
        PRPlan --> APICheck{"API verification<br/>running?"}
        APICheck -- Yes --> DeployWatch["Step 2.6: aidlc-deploy-watcher<br/><i>(PR merged into develop?)</i>"]
        DeployWatch --> Merged{"Merged?"}
        Merged -- No --> StopMerge(["Stop: human merges, then re-run verify"])
        Merged -- Yes --> APIVerify["Step 2.7: aidlc-api-verifier<br/><i>(07-api-verification.md)</i>"]
        APIVerify --> Verified{"All passed?"}
        Verified -- No --> FixLoop["Show failures to human.<br/>aidlc-implementer fix, reviewer,<br/>aidlc-pr-publisher pushes to same PR"]
        FixLoop --> DeployWatch
        APICheck -- No --> OpsCheck
        Verified -- Yes --> OpsCheck{"Operations active?"}
    end

    subgraph Phase4 ["Operations"]
        OpsCheck -- Yes --> OpsPlan["Step 3: aidlc-ops-planner<br/><i>(08-operations.md, plan only)</i>"]
        OpsCheck -- No --> Complete(["Done"])
        OpsPlan --> Complete
    end

    subgraph Governance ["Governance"]
        Reviewer["aidlc-reviewer<br/><i>(read-only second opinion)</i>"]
        Human{{"Human approval<br/>(auto-pilot when verdict is clean)"}}
        State[".gate-state.json<br/><i>(written by orchestrator)</i>"]
        GateGuard["aidlc-gate-guard.py<br/><i>(PreToolUse hook)</i>"]
        Reviewer -. verdict .-> Human
        Human -- "last_approved_stage" --> State
        State --> GateGuard
    end

    Architect -. "review: 03-design" .-> Reviewer
    ImpCode -. "review: 04-implementation-code" .-> Reviewer
    PRPlan -. "review: 06-pr-plan" .-> Reviewer
    GateGuard -. "allows or denies every stage delegation" .-> SC
```

Notes on the diagram:

- The reviewer runs by default at `03-design`, `04-implementation-code` and `06-pr-plan`, and at any stage that touches auth, security or schema. Other stages get the human gate only. `/aidlc` also reviews the test plan and test results.
- The gate guard does not depend on the reviewer. It checks every delegation tag against `last_approved_stage`. `aidlc-jira-fetcher` and `aidlc-reviewer` are not gated.
- In fast-track (low-risk) mode the hook also allows skipping ahead, for example `00-scope` to `04-implementation-code`, or `05-test-results` to `07-api-verification` or `08-operations`.
- Two revision cycles with "needs changes" on one stage stop the automatic loop (circuit breaker).

---

## Engineering Skills Suite

The plugin bundles a modular suite of engineering skills adhering to production best practices:

| Skill | Focus & Best Practices | Triggers / Use Cases |
| :--- | :--- | :--- |
| [fastapi-development](skills/fastapi-development/SKILL.md) | Async SQLAlchemy 2.0, Pydantic v2 schemas, dependency injection, non-blocking I/O, centralized exception handlers, lifespan management. | Building, refactoring, or reviewing FastAPI routers, schemas, dependencies, and services. |
| [django-development](skills/django-development/SKILL.md) | Service & Selector pattern, N+1 query elimination (`select_related`, `prefetch_related`), atomic transactions (`select_for_update`), non-blocking migrations, DRF/Ninja APIs, Celery tasks. | Building, optimizing, or reviewing Django apps, ORM queries, migrations, serializers, and background tasks. |
| [database-design-and-migrations](skills/database-design-and-migrations/SKILL.md) | 3NF relational modeling, UUIDv7 / BIGINT IDs, covering/partial indexing, zero-downtime expand-contract migrations, lock timeouts, concurrency locking. | Designing tables, writing Alembic/Django migrations, query optimization, deadlock prevention. |
| [frontend-modern-web](skills/frontend-modern-web/SKILL.md) | Feature-based React & Next.js architecture, strict TypeScript, TanStack Query server state, accessible semantic HTML, XSS prevention. | Creating or auditing React components, custom hooks, forms, state management, or UI performance. |
| [secure-coding-and-appsec](skills/secure-coding-and-appsec/SKILL.md) | OWASP Top 10 defenses, IDOR mitigation, parameterized queries, Argon2id/bcrypt password hashing, short-lived JWTs, constant-time comparisons, SSRF & path traversal guards, security headers. | Implementing or auditing authentication, authorization, cryptography, input validation, or sensitive endpoints. |
| [container-and-docker](skills/container-and-docker/SKILL.md) | Multi-stage Docker builds, non-root user (UID $\ge 10000$), build caching layer ordering, strict `.dockerignore`, JSON exec form for `SIGTERM` handling, health checks. | Writing, optimizing, or auditing Dockerfiles, container security profiles, and docker-compose. |
| [cloud-deployment-and-cicd](skills/cloud-deployment-and-cicd/SKILL.md) | 12-Factor config-code separation, automated CI/CD quality gates, Kubernetes manifests with resource limits and probes, zero-downtime rolling updates, isolated pre-deploy migration jobs. | Authoring CI/CD workflows (GitHub Actions, GitLab CI), Kubernetes/Helm manifests, release plans, and rollbacks. |
| [software-testing](skills/software-testing/SKILL.md) | Pytest fixtures, `httpx.AsyncClient` ASGI testing, `pytest-django`, transactional database rollbacks, boundary & auth testing, external mocking (`respx`). | Writing, planning, or reviewing unit, integration, and regression test suites. |
| [story-writing-and-scoping](skills/story-writing-and-scoping/SKILL.md) | INVEST criteria, vertical slicing, Gherkin acceptance criteria, risk assessment. | Scoping features, breaking down epics into user stories. |
| [ticket-triage-and-resolution](skills/ticket-triage-and-resolution/SKILL.md) | Bug vs feature triage, root cause analysis, regression test-first workflow, surgical non-breaking fixes. | Triaging bug tickets, resolving production incidents, writing regression tests. |

---

## Agent Inventory & Matrix

| Step | Agent | Phase | Stage Tag | Tools | Model | Consumes | Produces |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **-1** | [aidlc-jira-fetcher](agents/aidlc-jira-fetcher.md) | Intake | *(None)* | `Read, mcp__atlassian` | `haiku` | Jira ticket key | Restated request |
| **-0.5** | [aidlc-sentry-triager](agents/aidlc-sentry-triager.md) | Intake | `00-triage` | `Read, Grep, Glob, Bash, Write, mcp__sentry, mcp__atlassian` | `sonnet` | Sentry issue ID/URL | `00-triage.md` |
| **0** | [aidlc-scoper](agents/aidlc-scoper.md) | Scoping | `00-scope` | `Read, Grep, Glob, Write, Bash` | `haiku` | Restated request | `00-scope.md` |
| **1.1** | [aidlc-requirements-analyst](agents/aidlc-requirements-analyst.md) | Inception | `01-requirements` | `Read, Grep, Glob, Write, Edit` | `sonnet` | `00-scope.md` | `01-requirements.md` |
| **1.2** | [aidlc-story-writer](agents/aidlc-story-writer.md) | Inception | `02-user-stories` | `Read, Write, Edit` | `haiku` | `01-requirements.md` | `02-user-stories.md` |
| **1.3** | [aidlc-architect](agents/aidlc-architect.md) | Inception | `03-design` | `Read, Grep, Glob, Write, Edit, Bash, mcp__postgres` | `sonnet` | `01-requirements.md`, `02-user-stories.md` | `03-design.md` |
| **2.1** | [aidlc-implementer](agents/aidlc-implementer.md) | Construction | `04-implementation-plan` | `Read, Write, Edit, Bash, Grep, Glob, mcp__postgres` | `sonnet` | `03-design.md` | `04-implementation-plan.md` |
| **2.2** | [aidlc-implementer](agents/aidlc-implementer.md) | Construction | `04-implementation-code` | *(Same as above)* | `sonnet` | `04-implementation-plan.md` | Code changes & migrations |
| **2.3** | [aidlc-tester](agents/aidlc-tester.md) | Construction | `05-test-plan` | `Read, Write, Edit, Bash, Grep, Glob` | `sonnet` | Code diffs, `02-user-stories.md` | `05-test-plan.md` |
| **2.4** | [aidlc-tester](agents/aidlc-tester.md) | Construction | `05-test-results` | *(Same as above)* | `sonnet` | `05-test-plan.md` | Test execution results |
| **2.5** | [aidlc-pr-publisher](agents/aidlc-pr-publisher.md) | Delivery | `06-pr-plan` | `Read, Bash, Grep, Glob` | `sonnet` | `00-scope.md`, `04-plan.md`, `05-plan.md`, git diff | GitHub branch & PR |
| **2.6** | [aidlc-deploy-watcher](agents/aidlc-deploy-watcher.md) | Verification | *(None)* | `Bash, Read` | `haiku` | PR number / branch | Merge verification |
| **2.7** | [aidlc-api-verifier](agents/aidlc-api-verifier.md) | Verification | `07-api-verification` | `Read, Grep, Glob, Bash, Write, Edit, mcp__postman` | `sonnet` | Dev URL, auth token, diff | `07-api-verification.md` |
| **3** | [aidlc-ops-planner](agents/aidlc-ops-planner.md) | Operations | `08-operations` | `Read, Grep, Glob, Bash, Write` | `sonnet` | `00-scope.md`, `03-design.md`, CI/CD files | `08-operations.md` |
| **Audit** | [aidlc-reviewer](agents/aidlc-reviewer.md) | Governance | *(All Gates)* | `Read, Grep, Glob, Bash` | `sonnet` | Target stage artifact & inputs | Audit verdict & critique |

---

## Agent Grouping Taxonomies

### 1. By SDLC Lifecycle Phase (Pipeline Sequence)
- **Intake & Scoping**: `aidlc-jira-fetcher`, `aidlc-scoper`
- **Inception (Analysis & Design)**: `aidlc-requirements-analyst`, `aidlc-story-writer`, `aidlc-architect`
- **Construction (Engineering & Testing)**: `aidlc-implementer`, `aidlc-tester`
- **Delivery & Verification**: `aidlc-pr-publisher`, `aidlc-deploy-watcher`, `aidlc-api-verifier`
- **Operations**: `aidlc-ops-planner`
- **Quality Governance**: `aidlc-reviewer`

### 2. By Functional Archetype & Permissions
- **Analytical Planners** *(Read, Grep, Glob, Write documentation only)*:
  `aidlc-requirements-analyst`, `aidlc-story-writer`, `aidlc-ops-planner`
- **System Builders** *(Read, Write, Edit, Bash)*:
  `aidlc-implementer`, `aidlc-tester`
- **External Integrators & MCP Gateways**:
  `aidlc-jira-fetcher` (Atlassian MCP), `aidlc-architect` (Postgres MCP), `aidlc-api-verifier` (Postman MCP), `aidlc-pr-publisher` (GitHub CLI)
- **Auditors & Monitors** *(Strictly read-only / non-mutating)*:
  `aidlc-reviewer` (No Write/Edit), `aidlc-deploy-watcher` (Read-only `gh` CLI)

### 3. By Cost & Model Tier (Token Economics)
- **Fast / Lightweight (`haiku`)**:
  `aidlc-jira-fetcher`, `aidlc-scoper`, `aidlc-story-writer`, `aidlc-deploy-watcher`
- **Deep Reasoning & Code Synthesis (`sonnet`)**:
  `aidlc-requirements-analyst`, `aidlc-architect`, `aidlc-implementer`, `aidlc-tester`, `aidlc-reviewer`, `aidlc-pr-publisher`, `aidlc-api-verifier`, `aidlc-ops-planner`

---

## Governance, Gates, and Safety

### Output Contract Protocol
All 13 agents strictly adhere to the context hygiene contract: full artifacts are persisted to `aidlc-docs/<feature-slug>/`, and only a standardized status block is returned:
```
STATUS: COMPLETED | BLOCKED | NEEDS_INPUT

Summary:
- 3-5 concise bullets summarizing deliverables, key decisions, or open questions
```

### Stage Sequencing Hook (`hooks/aidlc-gate-guard.py`)
- Every subagent call to a stage-producing agent must start with `[STAGE:<feature-slug>:<stage-id>]`.
- The hook verifies that the requested stage is the valid successor to `last_approved_stage` recorded in `aidlc-docs/<feature-slug>/.gate-state.json`.
- Plugin-namespaced agent types (e.g. `aidlc:aidlc-architect`) are matched the same as bare names.
- `07-api-verification` is optional: `06-pr-plan` may advance directly to `08-operations`.
- Disabling review (`--no-review`) or human overrides (`--human-reviewed`) are recorded in `.gate-state.json` and honored by the hook. A human override needs `approved_by` and, optionally, `human_reviewed_through` (the last stage covered); without `approved_by` it is ignored.
- Bypasses (`[STANDALONE]`, human override, enforcement off, delegations with no prompt) and denials are appended to `aidlc-docs/.gate-audit.jsonl`.
- Empty or non-object hook input is denied (fail closed).

### Cost and Cycle Tracking (`hooks/aidlc-cost-tracker.py`)
- A `PostToolUse` hook records every subagent delegation (feature, stage, agent, model, tokens, duration, estimated cost) to `aidlc-docs/<feature-slug>/metrics.jsonl`. `[STANDALONE]` and untagged runs go to `aidlc-docs/_standalone/`.
- Prices live in `hooks/aidlc-pricing.json` (USD per million tokens, matched by model family). Edit them to your contract rates.
- Report per stage with `/aidlc:metrics [slug]`, or `python hooks/aidlc_metrics.py --feature <slug>`: runs, tokens, minutes, cost and rework runs.
- Cost reflects the usage the Agent tool reports. If a response has no usage, tokens are recorded as 0.

### Circuit Breakers
- **Revision Circuit Breaker**: If `aidlc-reviewer` returns "needs changes" twice on the same stage, automated re-delegation halts immediately to solicit human intervention.

### Standalone Execution & Direct Dev Mode
- For direct task execution without the full staged ceremony, prompts starting with `[STANDALONE]` (e.g. `[STANDALONE:dev]`, `[STANDALONE:test]`) bypass sequential gate checks.
- For complex development tasks, `aidlc-implementer` automatically plans first, pauses for human sign-off, and implements code upon approval.
- For test generation, `aidlc-tester` formulates a test coverage matrix, pauses for review, and writes/executes tests.

---

## Slash Commands

| Command | Purpose |
| :--- | :--- |
| `/aidlc <request>` | Run the full end-to-end multi-agent workflow. |
| `/aidlc:triage <sentry issue id or url>` | Triage a dev-environment Sentry issue (`00-triage.md`), then stop at a human gate. Fixes go through `/aidlc:quick` or `/aidlc:aidlc`. |
| `/aidlc:metrics [slug]` | Show cost, tokens, duration and rework per stage from `metrics.jsonl`. |
| `/aidlc:scope <request>` | Run intake and scoping only (`00-scope.md`). |
| `/aidlc:design <slug>` | Run Inception: requirements, user stories, and architecture design. |
| `/aidlc:build <slug>` | Run Construction: implementation planning, coding, and testing. |
| `/aidlc:ship <slug>` | Run Delivery: plan commit/branch/PR, review, and open GitHub PR. |
| `/aidlc:verify <slug>` | Run Dev Deployment Verification: check PR merge and execute API verification. |
| `/aidlc:ops <slug>` | Run Operations: deployment, rollback, and monitoring plan. |
| `/aidlc:quick <ticket or task>` | **Budget mode**: implement, test, one review, PR in four delegations. One approval pause, no stage documents. |
| `/aidlc:dev <task>` | **Direct Development**: Plans complex tasks, obtains approval, and writes code. |
| `/aidlc:test <target>` | **Direct Testing**: Plans test coverage, obtains approval, and executes tests. |
| `/aidlc:review <target>` | Run standalone `aidlc-reviewer` on an artifact, stage, or git diff. |

---

## Cost Guidance

Cost depends on agent count and how much context each agent re-reads. Rough planning numbers (not measured here; check your own usage):

| Path | Delegations | Fit |
| :--- | :--- | :--- |
| `/aidlc:quick` | 4 (implementer, tester, reviewer, publisher) | Clear acceptance criteria, no schema/auth/contract change. An 8-point ticket can fit a few dollars. |
| `/aidlc` fast-track | 6 to 8 | Medium risk, needs durable documents. |
| `/aidlc` full process | 12 or more | Schema, auth or breaking-contract changes. Budget more. |

To keep cost down: give a ticket with acceptance criteria, pass paths and diffs instead of pasted text, and avoid revision loops by settling decisions before the build starts.

---

## MCP Server Prerequisites (Optional / Recommended)

The AIDLC workflow integrates with external systems via MCP servers when available, with graceful fallbacks when disconnected:

| MCP Server | Used By Agent | Purpose | Graceful Fallback if Disconnected |
| :--- | :--- | :--- | :--- |
| **`atlassian`** | `aidlc-jira-fetcher` | Fetch Jira issue title, description, and acceptance criteria | User pastes ticket details directly into conversation |
| **`sentry`** | `aidlc-sentry-triager` | Fetch Sentry issue details and events (official server, `claude mcp add --transport http sentry https://mcp.sentry.dev/mcp`, then authenticate via `/mcp`) | User pastes event JSON directly into conversation |
| **`postgres`** | `aidlc-architect`, `aidlc-implementer` | Ground data models and migrations in live DB schema | Static inspection of SQLAlchemy / Alembic migration files |
| **`postman`** | `aidlc-api-verifier` | Author and update shared API test collections | Generate local `verify.sh` or `.http` scripts and run `curl` |

---

## Testing & Integrity Verification

Run the test suite using Python `unittest` or `pytest`:

```bash
python -m unittest discover tests
```

Tests verify:
- Frontmatter integrity, model definitions, and tool bindings across all agents ([tests/test_agent_contracts.py](tests/test_agent_contracts.py)).
- PreToolUse gate guard sequence rules and permission decisions ([tests/test_gate_guard.py](tests/test_gate_guard.py)).

