"""AIDLC cost and cycle metrics: record per-delegation usage and summarise it per feature (stdlib only).

Records go to aidlc-docs/<feature-slug>/metrics.jsonl, one line per subagent delegation.
Untagged or [STANDALONE] delegations are recorded under the "_standalone" feature.

Report: python hooks/aidlc_metrics.py [--dir <project>] [--feature <slug>] [--ticket <KEY>]
Cost per Jira ticket is derived from feature slugs that start with the ticket key.
"""

import argparse
import json
import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aidlc_stages import (
    STAGE_TAG_RE,
    STANDALONE_TAG_RE,
    TAG_SEARCH_LIMIT,
    extract_prompt_text,
    extract_subagent_name,
)

STANDALONE_FEATURE = "_standalone"
PRICING_FILE = Path(__file__).with_name("aidlc-pricing.json")
TOKENS_PER_MILLION = 1_000_000
# Feature slugs start with the Jira key when the run began from a ticket, e.g. "proj-123-inventory-api"
TICKET_SLUG_RE = re.compile(r"^([A-Za-z][A-Za-z0-9]+-\d+)(?:-|$)")


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    duration_ms: int = 0
    tool_uses: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens + self.cache_write_tokens + self.cache_read_tokens


@dataclass(frozen=True)
class MetricRecord:
    ts: str
    feature: str
    stage: str
    agent: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_write_tokens: int
    cache_read_tokens: int
    total_tokens: int
    duration_ms: int
    tool_uses: int
    cost_usd: float | None


def _as_int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def parse_usage(tool_response: Any) -> Usage:
    """Reads token usage from an Agent/Task tool response; missing or odd shapes count as zero."""
    if not isinstance(tool_response, dict):
        return Usage()
    usage = tool_response.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    return Usage(
        input_tokens=_as_int(usage.get("input_tokens")),
        output_tokens=_as_int(usage.get("output_tokens")),
        cache_write_tokens=_as_int(usage.get("cache_creation_input_tokens")),
        cache_read_tokens=_as_int(usage.get("cache_read_input_tokens")),
        duration_ms=_as_int(tool_response.get("totalDurationMs")),
        tool_uses=_as_int(tool_response.get("totalToolUseCount")),
    )


def load_pricing(path: Path = PRICING_FILE) -> dict[str, dict[str, float]]:
    """Returns {family: {input, output, cache_write, cache_read}} in USD per million tokens."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    models = raw.get("models")
    return models if isinstance(models, dict) else {}


def pick_rate(model: str, pricing: dict[str, dict[str, float]]) -> dict[str, float] | None:
    """Matches a model id to a pricing family by substring; unknown models fall back to 'default'."""
    lowered = model.lower()
    for family, rate in pricing.items():
        if family != "default" and family in lowered:
            return rate
    return pricing.get("default")


def compute_cost(usage: Usage, model: str, pricing: dict[str, dict[str, float]]) -> float | None:
    rate = pick_rate(model, pricing)
    if not rate:
        return None
    cost = (
        usage.input_tokens * rate["input"]
        + usage.output_tokens * rate["output"]
        + usage.cache_write_tokens * rate["cache_write"]
        + usage.cache_read_tokens * rate["cache_read"]
    ) / TOKENS_PER_MILLION
    return round(cost, 6)


def resolve_feature_stage(prompt: str) -> tuple[str, str]:
    """(feature, stage) from the prompt tag; standalone and untagged prompts map to _standalone."""
    prefix = prompt[:TAG_SEARCH_LIMIT]
    stage_match = STAGE_TAG_RE.search(prefix)
    if stage_match:
        return stage_match.group(1).strip(), stage_match.group(2).strip()
    standalone = STANDALONE_TAG_RE.search(prefix)
    return STANDALONE_FEATURE, (standalone.group(1) or "general") if standalone else "untagged"


def build_record(data: dict[str, Any], pricing: dict[str, dict[str, float]]) -> MetricRecord:
    tool_input = data.get("tool_input")
    model = tool_input.get("model") if isinstance(tool_input, dict) else None
    model_name = model if isinstance(model, str) and model else "default"
    feature, stage = resolve_feature_stage(extract_prompt_text(data))
    usage = parse_usage(data.get("tool_response"))
    return MetricRecord(
        ts=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        feature=feature,
        stage=stage,
        agent=extract_subagent_name(data) or "unspecified",
        model=model_name,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_write_tokens=usage.cache_write_tokens,
        cache_read_tokens=usage.cache_read_tokens,
        total_tokens=usage.total_tokens,
        duration_ms=usage.duration_ms,
        tool_uses=usage.tool_uses,
        cost_usd=compute_cost(usage, model_name, pricing),
    )


def append_record(base_dir: Path, record: MetricRecord) -> Path:
    target = base_dir / "aidlc-docs" / record.feature / "metrics.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "a", encoding="utf-8") as f:
        f.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")
    return target


def read_records(metrics_file: Path) -> list[MetricRecord]:
    """Skips malformed lines so one bad write never hides the rest of the history."""
    records: list[MetricRecord] = []
    for line in metrics_file.read_text(encoding="utf-8").splitlines():
        try:
            records.append(MetricRecord(**json.loads(line)))
        except (json.JSONDecodeError, TypeError):
            continue
    return records


@dataclass
class StageTotals:
    runs: int = 0
    tokens: int = 0
    duration_ms: int = 0
    cost_usd: float = 0.0
    unpriced_runs: int = 0


def add_record(row: StageTotals, record: MetricRecord) -> None:
    row.runs += 1
    row.tokens += record.total_tokens
    row.duration_ms += record.duration_ms
    if record.cost_usd is None:
        row.unpriced_runs += 1
    else:
        row.cost_usd += record.cost_usd


def summarise_stages(records: list[MetricRecord]) -> dict[str, StageTotals]:
    totals: dict[str, StageTotals] = defaultdict(StageTotals)
    for record in records:
        add_record(totals[record.stage], record)
    return dict(totals)


def extract_ticket(feature: str) -> str | None:
    """Upper-cased Jira key a feature slug starts with, or None for freeform features."""
    match = TICKET_SLUG_RE.match(feature)
    return match.group(1).upper() if match else None


def summarise_tickets(records_by_feature: dict[str, list[MetricRecord]]) -> dict[str, StageTotals]:
    """Totals per Jira ticket, summed across every feature slug carrying that key."""
    totals: dict[str, StageTotals] = defaultdict(StageTotals)
    for feature, records in records_by_feature.items():
        ticket = extract_ticket(feature)
        if not ticket:
            continue
        for record in records:
            add_record(totals[ticket], record)
    return dict(totals)


def format_ticket_report(tickets: dict[str, StageTotals]) -> str:
    lines = [f"{'ticket':<26}{'runs':>5}{'tokens':>12}{'minutes':>9}{'cost USD':>10}"]
    for ticket in sorted(tickets):
        row = tickets[ticket]
        lines.append(f"{ticket:<26}{row.runs:>5}{row.tokens:>12,}{row.duration_ms / 60_000:>9.1f}{row.cost_usd:>10.4f}")
    unpriced = sum(row.unpriced_runs for row in tickets.values())
    if unpriced:
        lines.append(f"Warning: {unpriced} run(s) have no price; ticket cost excludes them.")
    return "\n".join(lines)


def format_feature_report(feature: str, records: list[MetricRecord]) -> str:
    stages = summarise_stages(records)
    lines = [
        f"Feature: {feature}",
        f"{'stage':<26}{'runs':>5}{'tokens':>12}{'minutes':>9}{'cost USD':>10}",
    ]
    for stage in sorted(stages):
        row = stages[stage]
        lines.append(f"{stage:<26}{row.runs:>5}{row.tokens:>12,}{row.duration_ms / 60_000:>9.1f}{row.cost_usd:>10.4f}")
    total_cost = sum(row.cost_usd for row in stages.values())
    total_tokens = sum(row.tokens for row in stages.values())
    total_ms = sum(row.duration_ms for row in stages.values())
    rework = sum(row.runs - 1 for row in stages.values())
    unpriced = sum(row.unpriced_runs for row in stages.values())
    lines.append(f"{'TOTAL':<26}{len(records):>5}{total_tokens:>12,}{total_ms / 60_000:>9.1f}{total_cost:>10.4f}")
    lines.append(f"Rework runs (repeat delegations to the same stage): {rework}")
    if unpriced:
        lines.append(
            f"Warning: {unpriced} run(s) have no price (unknown model or no pricing file); cost excludes them."
        )
    return "\n".join(lines)


def build_report(base_dir: Path, feature: str | None, ticket: str | None = None) -> str:
    files = sorted((base_dir / "aidlc-docs").glob("*/metrics.jsonl"))
    if feature:
        files = [f for f in files if f.parent.name == feature]
    if ticket:
        files = [f for f in files if extract_ticket(f.parent.name) == ticket.upper()]
    records_by_feature = {f.parent.name: read_records(f) for f in files}
    if not records_by_feature:
        return "No metrics recorded."
    sections = [format_feature_report(name, records) for name, records in records_by_feature.items()]
    tickets = summarise_tickets(records_by_feature)
    if tickets:
        sections.append(format_ticket_report(tickets))
    return "\n\n".join(sections)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Summarise AIDLC cost and cycle metrics per feature.")
    parser.add_argument("--dir", type=Path, default=Path.cwd(), help="project root containing aidlc-docs/")
    parser.add_argument("--feature", help="limit the report to one feature slug")
    parser.add_argument("--ticket", help="limit the report to features of one Jira ticket, e.g. PROJ-123")
    args = parser.parse_args(argv)
    print(build_report(args.dir, args.feature, args.ticket))


if __name__ == "__main__":
    main()
