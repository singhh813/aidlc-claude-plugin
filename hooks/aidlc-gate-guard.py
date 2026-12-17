#!/usr/bin/env python3
"""
hooks/aidlc-gate-guard.py

PreToolUse hook for Task and Agent tool calls in the AIDLC multi-agent system.
Enforces AIDLC stage sequencing: a delegation to a stage-producing subagent
must be tagged "[STAGE:<feature-slug>:<stage-id>]" in its prompt text,
and that stage must be the legitimate next step after
aidlc-docs/<feature-slug>/.gate-state.json's last_approved_stage.

Deliberately dependency-free (standard library only), so it works on Windows, macOS and Linux.
Bypasses (standalone tag, human override, enforcement off, unrecognised delegations)
are appended to aidlc-docs/.gate-audit.jsonl so they stay visible.
"""

import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn

from aidlc_stages import (
    FIRST_STAGES,
    NORMALIZED_STAGE_PRODUCING_AGENTS,
    STAGE_PRODUCING_AGENTS,
    STAGE_TAG_RE,
    STAGES,
    STANDALONE_TAG_RE,
    TAG_SEARCH_LIMIT,
    extract_prompt_text,
    extract_subagent_name,
    normalize_agent_name,
)

__all__ = ["STAGES", "STAGE_PRODUCING_AGENTS", "FIRST_STAGES", "normalize_agent_name", "main"]

AUDIT_FILE = "aidlc-docs/.gate-audit.jsonl"

# Stages after code start are not derivable from STAGES order alone: these are the optional skips.
LATE_FAST_TRACK: dict[str, list[str]] = {
    "04-implementation-plan": ["04-implementation-code", "05-test-plan"],
    "04-implementation-code": ["05-test-plan", "05-test-results"],
    "05-test-plan": ["05-test-results"],
    "05-test-results": ["06-pr-plan", "07-api-verification", "08-operations"],
    "06-pr-plan": ["07-api-verification", "08-operations"],
    "07-api-verification": ["08-operations"],
}


def configure_utf8_streams() -> None:
    """Ensure UTF-8 stream decoding/encoding across all platforms (specifically Windows)."""
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


@dataclass(frozen=True)
class Decision:
    verdict: str  # "allow" | "deny"
    reason: str
    audit_event: str = ""  # non-empty: record in the audit log (bypass or unusual path)


@dataclass(frozen=True)
class StageRequest:
    slug: str
    stage: str


@dataclass(frozen=True)
class GateState:
    last_approved: str
    enforcement: str
    mode: str
    risk: str
    human_reviewed: bool
    approved_by: str
    human_reviewed_through: str

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> "GateState":
        return cls(
            last_approved=str(raw.get("last_approved_stage") or "").strip(),
            enforcement=str(raw.get("enforcement", "on")).lower(),
            mode=str(raw.get("mode", "")).lower(),
            risk=str(raw.get("risk", "")).lower(),
            human_reviewed=raw.get("human_reviewed") is True,
            approved_by=str(raw.get("approved_by") or "").strip(),
            human_reviewed_through=str(raw.get("human_reviewed_through") or "").strip(),
        )

    def is_fast_track(self) -> bool:
        return self.mode == "fast-track" or self.risk == "low"

    def has_no_approval(self) -> bool:
        return self.last_approved.lower() in ("", "none")


def emit_decision(decision: Decision) -> NoReturn:
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision.verdict,
            "permissionDecisionReason": decision.reason,
        }
    }
    print(json.dumps(output))
    sys.exit(0)


def allow(reason: str, audit_event: str = "") -> Decision:
    return Decision("allow", reason, audit_event)


def deny(reason: str) -> Decision:
    return Decision("deny", reason)


def write_audit(base_dir: Path, decision: Decision, request: StageRequest | None) -> None:
    """Appends bypass/deny events to the audit log; a logging failure must never block the workflow."""
    if not decision.audit_event and decision.verdict != "deny":
        return
    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "event": decision.audit_event or "deny",
        "decision": decision.verdict,
        "feature": request.slug if request else "",
        "stage": request.stage if request else "",
        "reason": decision.reason,
    }
    target = base_dir / AUDIT_FILE
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"aidlc-gate-guard: audit log write failed: {e}", file=sys.stderr)


def parse_payload(raw_input: str) -> dict[str, Any] | Decision:
    if not raw_input.strip():
        return deny("aidlc-gate-guard: empty input received — cannot verify the delegation.")
    try:
        data = json.loads(raw_input)
    except json.JSONDecodeError as e:
        return deny(f"aidlc-gate-guard: failed to parse JSON input from hook event: {e}")
    if not isinstance(data, dict):
        return deny("aidlc-gate-guard: non-dict payload received — cannot verify the delegation.")
    return data


def resolve_base_dir(data: dict[str, Any]) -> Path:
    """Payload 'cwd' wins over the process cwd."""
    cwd = data.get("cwd")
    return Path(cwd) if cwd and isinstance(cwd, str) else Path.cwd()


def parse_request(data: dict[str, Any]) -> StageRequest | Decision:
    """Classifies the delegation: a gated stage request, or an immediate decision."""
    subagent_name = extract_subagent_name(data)
    is_stage_producing = normalize_agent_name(subagent_name) in NORMALIZED_STAGE_PRODUCING_AGENTS
    prompt_text = extract_prompt_text(data)

    if not prompt_text:
        if is_stage_producing:
            return deny(
                f"aidlc-gate-guard: delegation to stage-producing subagent '{subagent_name}' "
                "missing required prompt and [STAGE:<feature-slug>:<stage-id>] tag."
            )
        return allow(
            "aidlc-gate-guard: no recognizable prompt field on this delegation — allowing.",
            audit_event="no-prompt",
        )

    # Top portion of the prompt only; standalone is case-insensitive and tolerates markdown decoration
    search_prefix = prompt_text[:TAG_SEARCH_LIMIT]
    standalone = STANDALONE_TAG_RE.search(search_prefix)
    if standalone:
        mode = standalone.group(1) or "general"
        return allow(
            f"aidlc-gate-guard: standalone mode '{mode}' active — allowing direct execution without stage gates.",
            audit_event=f"standalone:{mode}",
        )

    stage_match = STAGE_TAG_RE.search(search_prefix)
    if not stage_match:
        if is_stage_producing:
            return deny(
                f"aidlc-gate-guard: delegation to stage-producing subagent '{subagent_name}' "
                "must begin with '[STAGE:<feature-slug>:<stage-id>]'. Tag was missing or malformed."
            )
        return allow(
            f"aidlc-gate-guard: subagent '{subagent_name or 'unspecified'}' without [STAGE:...] tag — "
            "not a gated AIDLC stage delegation."
        )

    stage = stage_match.group(2).strip()
    if stage not in STAGES:
        return deny(
            f"aidlc-gate-guard: '{stage}' is not a recognized AIDLC stage id. "
            f"Valid stages in sequence: {', '.join(STAGES)}"
        )
    return StageRequest(slug=stage_match.group(1).strip(), stage=stage)


def load_state(state_file: Path) -> GateState | Decision:
    try:
        with open(state_file, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        return deny(f"aidlc-gate-guard: failed to read state file {state_file}: {e}")
    if not isinstance(raw, dict):
        return deny(f"aidlc-gate-guard: state file {state_file} does not contain a JSON object.")
    return GateState.from_json(raw)


def check_human_override(request: StageRequest, state: GateState) -> Decision | None:
    """Honoured only with a recorded approver and, if set, a stage limit."""
    if not (state.human_reviewed and state.approved_by):
        return None
    through = state.human_reviewed_through
    if through:
        if through not in STAGES or STAGES.index(request.stage) > STAGES.index(through):
            return None
    return allow(
        f"aidlc-gate-guard: human_reviewed is enabled by '{state.approved_by}' — "
        f"allowing stage '{request.stage}' under human authority.",
        audit_event="human-override",
    )


def check_fast_track(request: StageRequest, state: GateState) -> Decision | None:
    """Risk-adaptive fast-track: permits skipping Inception / intermediate planning stages."""
    if not state.is_fast_track():
        return None
    last_idx = STAGES.index(state.last_approved)
    code_idx = STAGES.index("04-implementation-code")
    if last_idx < code_idx:
        allowed = STAGES[last_idx + 1 : code_idx + 1]
    else:
        allowed = LATE_FAST_TRACK.get(state.last_approved, [])
    if request.stage not in allowed:
        return None
    return allow(
        f"aidlc-gate-guard: '{request.stage}' is permitted in fast-track/low-risk mode after '{state.last_approved}'.",
        audit_event="fast-track",
    )


def check_sequence(request: StageRequest, state: GateState, state_file: Path) -> Decision:
    last_approved = state.last_approved
    if last_approved not in STAGES:
        return deny(
            f"aidlc-gate-guard: {state_file}'s last_approved_stage ('{last_approved}') "
            "is not a recognized stage id — fix the state file before proceeding."
        )

    req_idx = STAGES.index(request.stage)
    last_idx = STAGES.index(last_approved)

    # Re-running the current stage (revision), or advancing by exactly one step
    if req_idx in (last_idx, last_idx + 1):
        return allow(
            f"aidlc-gate-guard: '{request.stage}' is a valid next/current stage after last-approved '{last_approved}'."
        )

    # Explicit rework: an earlier stage may re-run, but .gate-state.json must be updated afterwards
    if req_idx < last_idx:
        return allow(
            f"aidlc-gate-guard: re-running prior stage '{request.stage}' (prior approval was '{last_approved}'). "
            "Remember to record updated gate approvals before advancing."
        )

    # 07-api-verification is optional (only API-touching features): 06 -> 08 is a legitimate step
    if last_approved == "06-pr-plan" and request.stage == "08-operations":
        return allow("aidlc-gate-guard: '08-operations' follows '06-pr-plan' when API verification is not run.")

    fast_track = check_fast_track(request, state)
    if fast_track:
        return fast_track

    return deny(
        f"aidlc-gate-guard: requested stage '{request.stage}' skips ahead of last-approved stage "
        f"'{last_approved}' in {state_file}. Complete and record approval of intervening stage(s) first "
        "(or enable fast-track/low-risk mode in .gate-state.json for low-risk changes)."
    )


def check_state(request: StageRequest, base_dir: Path) -> Decision:
    state_file = base_dir / "aidlc-docs" / request.slug / ".gate-state.json"

    if not state_file.exists():
        if request.stage in FIRST_STAGES:
            return allow("aidlc-gate-guard: first stage (00-scope) for a new feature — no prior state required.")
        return deny(
            f"aidlc-gate-guard: no {state_file} found, but requested stage '{request.stage}' "
            "is not the first stage. Run 00-scope first, or create .gate-state.json if prior stages ran earlier."
        )

    state = load_state(state_file)
    if isinstance(state, Decision):
        return state

    if state.enforcement == "off":
        return allow(
            "aidlc-gate-guard: enforcement is off for this run (review/gate skipped by human request).",
            audit_event="enforcement-off",
        )

    override = check_human_override(request, state)
    if override:
        return override

    if state.has_no_approval():
        if request.stage in FIRST_STAGES:
            return allow("aidlc-gate-guard: no stage approved yet — 00-scope may proceed.")
        return deny(
            f"aidlc-gate-guard: {state_file} shows no stage approved yet, but requested stage "
            f"'{request.stage}' is not first. Complete and record approval of 00-scope first."
        )

    return check_sequence(request, state, state_file)


def evaluate(raw_input: str) -> tuple[Decision, Path, StageRequest | None]:
    base_dir = Path.cwd()
    payload = parse_payload(raw_input)
    if isinstance(payload, Decision):
        return payload, base_dir, None

    base_dir = resolve_base_dir(payload)
    request = parse_request(payload)
    if isinstance(request, Decision):
        return request, base_dir, None
    return check_state(request, base_dir), base_dir, request


def main() -> None:
    configure_utf8_streams()
    decision, base_dir, request = evaluate(sys.stdin.read())
    write_audit(base_dir, decision, request)
    emit_decision(decision)


if __name__ == "__main__":
    main()
