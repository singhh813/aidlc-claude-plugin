---
description: Budget mode — ticket or task to reviewed PR in four delegations, no stage documents, one approval pause
---

Use the `aidlc` skill in **budget mode**. Goal: a medium ticket (about 8 points) done for a few dollars. Cost comes from agent count and re-read context, so keep both small.

1. **Intake**: if the request has a Jira key, delegate to `aidlc-jira-fetcher` once. Otherwise use the request as written. Do not spawn `aidlc-scoper`.
2. **Build** — one `aidlc-implementer` with `[STANDALONE:dev]`. It plans in the chat reply (no `aidlc-docs/` files). Show the plan to the human and **pause once**. After approval, resume the same agent to write code and run linters.
3. **Test** — one fresh `aidlc-tester` with `[STANDALONE:test]`. Tell it: "Plan inline, do not pause for approval; map tests to the acceptance criteria; run the tests." Give it the changed file list, not file contents.
4. **Review** — one `aidlc-reviewer` on the `git diff` only (not the documents). Run it once. If it returns `needs changes`, send findings to the implementer, then ask the human before a second review.
5. **Publish** — `aidlc-pr-publisher` with `[STANDALONE]`; plan, show it, publish after approval.

Rules for every delegation:
- Pass file paths and diffs by reference. Never paste artifacts into a prompt.
- Stop at `BLOCKED`, `NEEDS_INPUT`, failing tests, or schema/auth/contract changes. For those, switch to `/aidlc`.
- Report to the human at the end: files changed, test result, review verdict, PR URL.

Request: $ARGUMENTS
