---
description: Show cost, token, duration and rework metrics per AIDLC stage for a feature
---

Report AIDLC cost and cycle metrics:
1. Run `python3 "${CLAUDE_PLUGIN_ROOT}/hooks/aidlc_metrics.py"` from the project root. If `$ARGUMENTS` looks like a Jira key (e.g. PROJ-123), add `--ticket <KEY>`; if it is a feature slug, add `--feature <slug>`.
2. Show the table as printed. Do not estimate or fill in missing numbers.
3. Point out the most expensive stage, the cost per ticket, and any stage with rework runs. If the output says "No metrics recorded", say that the cost-tracker hook has not run yet for this project.

Request: $ARGUMENTS
