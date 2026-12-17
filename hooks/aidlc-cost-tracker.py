#!/usr/bin/env python3
"""
hooks/aidlc-cost-tracker.py

PostToolUse hook for Task and Agent tool calls. Records token usage, duration and
estimated cost of each subagent delegation to aidlc-docs/<feature-slug>/metrics.jsonl.
Observational only: it never blocks the workflow, and failures go to stderr.
"""

import json
import sys
from pathlib import Path
from typing import Any

from aidlc_metrics import append_record, build_record, load_pricing


def resolve_base_dir(data: dict[str, Any]) -> Path:
    cwd = data.get("cwd")
    return Path(cwd) if cwd and isinstance(cwd, str) else Path.cwd()


def main() -> None:
    for stream in (sys.stdin, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        data = json.loads(sys.stdin.read())
    except json.JSONDecodeError as e:
        print(f"aidlc-cost-tracker: invalid hook payload: {e}", file=sys.stderr)
        return
    if not isinstance(data, dict):
        return

    record = build_record(data, load_pricing())
    try:
        append_record(resolve_base_dir(data), record)
    except OSError as e:
        print(f"aidlc-cost-tracker: could not write metrics: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
