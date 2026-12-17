"""Tests for hooks/aidlc_metrics.py and the aidlc-cost-tracker hook."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "hooks"))

import aidlc_metrics as m  # noqa: E402

PRICING = {"sonnet": {"input": 3.0, "output": 15.0, "cache_write": 3.75, "cache_read": 0.3}}


def agent_event(prompt: str, usage: dict[str, int] | None = None, model: str = "sonnet") -> dict[str, object]:
    response: dict[str, object] = {"totalDurationMs": 60_000, "totalToolUseCount": 4}
    if usage is not None:
        response["usage"] = usage
    return {
        "tool_input": {"subagent_type": "aidlc-architect", "prompt": prompt, "model": model},
        "tool_response": response,
    }


def test_compute_cost_known_model_prices_all_token_kinds() -> None:
    usage = m.Usage(input_tokens=1_000_000, output_tokens=1_000_000, cache_write_tokens=0, cache_read_tokens=1_000_000)
    assert m.compute_cost(usage, "claude-sonnet-5-5", PRICING) == pytest.approx(18.3)


def test_compute_cost_unknown_model_without_default_returns_none() -> None:
    assert m.compute_cost(m.Usage(input_tokens=5), "mystery", PRICING) is None


def test_parse_usage_odd_shapes_count_as_zero() -> None:
    assert m.parse_usage("text").total_tokens == 0
    assert m.parse_usage({"usage": {"input_tokens": "x", "output_tokens": True}}).total_tokens == 0


def test_build_record_reads_stage_tag_and_usage() -> None:
    event = agent_event("[STAGE:feat-a:03-design]\nGo", {"input_tokens": 100, "output_tokens": 50})
    record = m.build_record(event, PRICING)
    assert (record.feature, record.stage, record.total_tokens) == ("feat-a", "03-design", 150)
    assert record.duration_ms == 60_000


def test_build_record_standalone_goes_to_standalone_feature() -> None:
    record = m.build_record(agent_event("[STANDALONE:dev]\nx"), PRICING)
    assert (record.feature, record.stage) == (m.STANDALONE_FEATURE, "dev")


def test_report_counts_rework_runs(tmp_path: Path) -> None:
    event = agent_event("[STAGE:feat-a:03-design]\nGo", {"input_tokens": 10, "output_tokens": 10})
    for _ in range(2):
        m.append_record(tmp_path, m.build_record(event, PRICING))
    report = m.build_report(tmp_path, "feat-a")
    assert "Rework runs (repeat delegations to the same stage): 1" in report


def test_report_without_metrics_says_so(tmp_path: Path) -> None:
    assert m.build_report(tmp_path, None) == "No metrics recorded."


def test_cost_tracker_hook_writes_metrics_file(tmp_path: Path) -> None:
    event = agent_event("[STAGE:feat-b:01-requirements]\nGo", {"input_tokens": 1, "output_tokens": 1})
    event["cwd"] = str(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "hooks" / "aidlc-cost-tracker.py")],
        input=json.dumps(event),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    line = (tmp_path / "aidlc-docs" / "feat-b" / "metrics.jsonl").read_text(encoding="utf-8").splitlines()[0]
    assert json.loads(line)["stage"] == "01-requirements"


@pytest.mark.parametrize(
    ("feature", "expected"),
    [("proj-123-inventory-api", "PROJ-123"), ("PROJ-9", "PROJ-9"), ("inventory-rest-api", None), ("_standalone", None)],
)
def test_extract_ticket_reads_leading_jira_key(feature: str, expected: str | None) -> None:
    assert m.extract_ticket(feature) == expected


def test_report_sums_cost_per_ticket_across_features(tmp_path: Path) -> None:
    usage = {"input_tokens": 1_000_000, "output_tokens": 0}
    for slug in ("proj-1-api", "proj-1-ui", "proj-2-api"):
        m.append_record(tmp_path, m.build_record(agent_event(f"[STAGE:{slug}:03-design]\nGo", usage), PRICING))
    report = m.build_report(tmp_path, None)
    assert "PROJ-1" in report.split("ticket", 1)[1]
    assert any(line.startswith("PROJ-1 ") and line.rstrip().endswith("6.0000") for line in report.splitlines())
    filtered = m.build_report(tmp_path, None, "proj-2")
    assert "proj-1" not in filtered
