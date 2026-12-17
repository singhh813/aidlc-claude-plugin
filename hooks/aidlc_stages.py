"""Shared AIDLC stage definitions and payload helpers for the plugin hooks (stdlib only)."""

import re
from typing import Any

STAGES: list[str] = [
    "00-triage",
    "00-scope",
    "01-requirements",
    "02-user-stories",
    "03-design",
    "04-implementation-plan",
    "04-implementation-code",
    "05-test-plan",
    "05-test-results",
    "06-pr-plan",
    "07-api-verification",
    "08-operations",
]

# Stage-producing subagents (canonical filenames without .md)
STAGE_PRODUCING_AGENTS: set[str] = {
    "aidlc-sentry-triager",
    "aidlc-scoper",
    "aidlc-requirements-analyst",
    "aidlc-story-writer",
    "aidlc-architect",
    "aidlc-implementer",
    "aidlc-tester",
    "aidlc-pr-publisher",
    "aidlc-api-verifier",
    "aidlc-ops-planner",
}

# Triage is an optional entry stage that precedes scope; either may start a new feature
FIRST_STAGES: set[str] = {"00-triage", "00-scope"}

# Tags are searched only in the top of the prompt
TAG_SEARCH_LIMIT = 500
STAGE_TAG_RE = re.compile(r"\[STAGE\s*:\s*([A-Za-z0-9_-]+)\s*:\s*([A-Za-z0-9_-]+)\s*\]")
STANDALONE_TAG_RE = re.compile(r"\[STANDALONE(?::([^\]]+))?\]", re.IGNORECASE)

PROMPT_FIELDS = ("prompt", "description", "message", "instruction", "task")
AGENT_FIELDS = ("subagent_type", "subagent", "agent_name", "agent", "name", "type")


def normalize_agent_name(name: str) -> str:
    """Strips hyphens, underscores, spaces and lowercases for flexible matching."""
    if not isinstance(name, str):
        return ""
    name = name.rsplit(":", 1)[-1]  # plugin-namespaced types, e.g. "aidlc:aidlc-architect"
    return re.sub(r"[^a-zA-Z0-9]", "", name).lower()


NORMALIZED_STAGE_PRODUCING_AGENTS: set[str] = {normalize_agent_name(a) for a in STAGE_PRODUCING_AGENTS}


def _first_string_field(data: dict[str, Any], fields: tuple[str, ...]) -> str:
    candidates = [data]
    tool_input = data.get("tool_input")
    if isinstance(tool_input, dict):
        candidates.insert(0, tool_input)

    for candidate in candidates:
        for field in fields:
            value = candidate.get(field)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def extract_prompt_text(data: dict[str, Any]) -> str:
    """Extracts prompt text from standard tool_input shapes."""
    return _first_string_field(data, PROMPT_FIELDS)


def extract_subagent_name(data: dict[str, Any]) -> str:
    """Extracts target subagent name or type from standard tool_input shapes."""
    return _first_string_field(data, AGENT_FIELDS)
