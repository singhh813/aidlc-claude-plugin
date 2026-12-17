---
description: Run the multi-agent AIDLC (AI-Driven Development Life Cycle) workflow for a feature or change
---

Use the `aidlc` skill to orchestrate the AI-Driven Development Life Cycle workflow for the following request with zero ceremony overhead and auto-pilot execution:

### 1. Pre-Flight Auto-Triage (Fast-Path for Small Changes)
Before spawning any subagent, assess the request size:
- **Small / Focused Changes (< 3 files, bug fix, single endpoint tweak, minor refactoring, no DB migrations, no auth changes)**:
  - **Do NOT spawn `aidlc-scoper` or start multi-agent ceremony.**
  - Execute directly via direct development mode (`[STANDALONE:dev]`): make the targeted code edit, run linters/formatters, execute relevant unit tests, and return in a single turn (~20 seconds, ~$0.02).

### 2. Multi-Agent Staged Flow (For Non-Trivial Features)
If the change is non-trivial (new service, complex feature, database migration, or cross-cutting architecture):
1. **Intake**: If the request contains a Jira ticket key (e.g. "PROJ-123"), delegate to `aidlc-jira-fetcher` first. Then delegate to `aidlc-scoper` with the restated request.
   - Cost-sensitive or well-specified ticket (clear acceptance criteria, no schema/auth change)? Use `/aidlc:quick` instead.
2. **Auto-Pilot Progression (Zero Gate Delay on Low Risk)**:
   - Run on **Auto-Pilot** through intermediate stages (short design -> construction -> testing) without pausing for human approval at every step as long as intermediate outputs are clean (`STATUS: COMPLETED`).
   - Present the deliverables, diff, and test summary **once at the end** for human review and sign-off.
   - **Pause ONLY if**: an agent returns `NEEDS_INPUT` or `BLOCKED`, the reviewer flags `needs changes`, tests fail, or an explicit high-risk decision (DB schema migration, auth/crypto boundary) requires human confirmation.
3. **Selective Review**: Audit only high-value gates (`03-design`, `04-implementation-code`, `06-pr-plan`), never intermediate planning documents.
4. **Fresh Subagents**: Always delegate construction and testing to fresh subagent instances referencing disk artifacts to prevent token context bloat.

Request: $ARGUMENTS
