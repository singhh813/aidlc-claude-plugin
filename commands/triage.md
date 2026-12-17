---
description: Triage a Sentry issue (dev environment) with aidlc-sentry-triager and generate 00-triage.md
---

Use the `aidlc` skill to execute only the Sentry Triage stage for the following request:
1. Parse the request for a Sentry issue ID or URL, and an optional Jira key. If no issue is given, ask the user for one and stop.
2. Derive `<feature-slug>` (`sentry-<short-id>`) and delegate to `aidlc-sentry-triager` with tag `[STAGE:<feature-slug>:00-triage]` to write `aidlc-docs/<feature-slug>/00-triage.md`.
3. Delegate to `aidlc-reviewer` for an independent check of the report, unless the user asked to skip review.
4. Present the triage report to the user for approval. Once approved, record `00-triage` in `.gate-state.json`.
5. If the recommendation is a fix and the user approves, suggest the next command: `/aidlc:quick` for a small fix or `/aidlc:aidlc` for a larger one, with the path to `00-triage.md` as input. Do not start the fix yourself. Stop here.

Request: $ARGUMENTS
