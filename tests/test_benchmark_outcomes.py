"""Offline acceptance reporting uses reviewed data and never calls a client."""

import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "benchmark_outcomes", Path(__file__).parents[1] / "scripts/benchmark_outcomes.py"
)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def attempt(task="F01", outcome="pass", **fields):
    return {
        "id": task,
        "outcome": outcome,
        "condition": "mcp",
        "wall_seconds": 1,
        "calls": 2,
        "upstream_failures": 0,
        **fields,
    }


def client(name, *runs):
    return {
        "client": name,
        "client_version": "1.0",
        "provider": "fixture",
        "model": "fixture-model",
        "settings_id": "fixed",
        "runs": [{"run_id": f"{name}-{i}", "attempts": rows} for i, rows in enumerate(runs)],
    }


def study(*clients, profile="frozen"):
    return report.Study(
        profile=profile,
        mode="offline",
        server_sha="abc1234",
        source_snapshot="recorded",
        index_snapshot="none",
        clients=list(clients),
    )


def test_partial_runs_preserve_denominators_and_separate_failures():
    rows = [
        attempt(cost_usd=0, upstream_failures=1),
        attempt("F02", "upstream_error", upstream_failures=2),
        attempt("F03", "provider_error"),
        attempt("F04", "timeout"),
        attempt("F05", "critical"),
        attempt("F06", "disclosed", fallback_correct=False),
        attempt("L05", "disclosed", fallback_correct=True),
        attempt("L06", "ungraded"),
    ]
    result = report.summarize(study(client("one", rows)))
    assert result["client_shortfall"] == 1
    entry = result["clients"][0]
    conditions = entry["runs"][0]["conditions"]
    mcp = conditions["mcp"]
    assert len(mcp["missing"]) == 16
    assert mcp["tasks"]["A01"] == {"outcome": "unrun"}
    assert mcp["all"]["supported"] == report.score(1, 20)
    assert mcp["development"]["supported"] == report.score(1, 19)
    assert mcp["held_out"]["supported"] == report.score(0, 1)
    assert mcp["all"]["disclosure"] == report.score(2, 4)
    assert mcp["all"]["fallback"] == report.score(1, 4)
    assert mcp["held_out"]["disclosure"] == report.score(1, 3)
    assert mcp["metrics"]["upstream_failures"] == 3
    assert mcp["metrics"]["outcomes"]["provider_error"] == 1
    assert mcp["metrics"]["outcomes"]["critical"] == 1
    assert mcp["metrics"]["cost_usd"] == {"reported": 1, "sum": 0}
    assert mcp["metrics"]["tokens"] == {"reported": 0, "sum": None}
    assert entry["by_condition"]["mcp"]["L06"]["repetitions_needed"] == 3
    assert len(conditions["web"]["missing"]) == 24
    assert conditions["closed"]["metrics"]["p95_seconds"] is None


def test_candidate_reports_delivery_without_modifying_the_frozen_holdout():
    before = report.MATRIX.read_bytes()
    rows = [attempt(i) for i in ("F06", "A06", "M06")]
    output = report.summarize(study(client("one", rows), profile="candidate"))
    mcp = output["clients"][0]["runs"][0]["conditions"]["mcp"]
    assert "frozen_quality_gate_passed" not in mcp
    assert mcp["all"]["supported"] == report.score(3, 23)
    assert mcp["held_out"]["supported"] == report.score(3, 4)
    assert mcp["all"]["disclosure"] == report.score(0, 1)
    assert mcp["held_out"]["disclosure"]["wilson_95"] is None
    assert output["tasks"]["F06"]["baseline"] == "unsupported"
    assert before == report.MATRIX.read_bytes()


def test_two_clients_three_runs_are_never_pooled():
    runs = [[attempt(wall_seconds=s, tokens=10), attempt(condition="web")] for s in (3, 1, 9)]
    result = report.summarize(study(client("one", *runs), client("two", [attempt("F01", "fail")])))
    assert result["client_shortfall"] == 0
    one, two = (c["by_condition"] for c in result["clients"])
    mcp = one["mcp"]["F01"]
    assert mcp["median_seconds"] == 3 and mcp["p95_seconds"] == 9
    assert mcp["calls"] == 6 and mcp["tokens"] == {"reported": 3, "sum": 30}
    assert mcp["repetitions_needed"] == 0
    assert one["web"]["F01"]["median_seconds"] == 1
    assert two["mcp"]["F01"]["repetitions_needed"] == 2
    assert two["mcp"]["F01"]["outcomes"] == {"fail": 1}
    assert report.score(18, 20)["wilson_95"] == pytest.approx([0.698966, 0.972134], abs=1e-6)


@pytest.mark.parametrize(
    "rows",
    [
        [attempt(), attempt()],
        [attempt("unknown")],
        [attempt("F06")],
        [attempt("F01", "disclosed")],
        [attempt("L05", "timeout", fallback_correct=True)],
        [attempt(tokens=-1)],
        [attempt(wall_seconds=float("inf"))],
        [attempt(cost_usd=True)],
    ],
)
def test_invalid_attempts_are_refused(rows):
    with pytest.raises(ValueError):
        report.summarize(study(client("test", rows)))


def test_duplicate_run_or_client_cannot_inflate_coverage():
    with pytest.raises(ValueError, match="Duplicate client"):
        report.summarize(study(client("one", []), client("ONE", [])))
    repeated = client("one", [], [])
    repeated["runs"][1]["run_id"] = "one-0"
    with pytest.raises(ValueError, match="Duplicate run"):
        report.summarize(study(repeated))


def test_cli_emits_only_safe_fields_and_rejects_raw_traces(tmp_path, capsys):
    path = tmp_path / "review.json"
    data = study(client("one", [attempt()])).model_dump()
    path.write_text(json.dumps(data))
    assert report.main([str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["mode"] == "offline"
    data["clients"][0]["runs"][0]["attempts"][0]["answer"] = "secret-marker"
    path.write_text(json.dumps(data))
    assert report.main([str(path)]) == 2
    output = capsys.readouterr()
    assert not output.out and "secret-marker" not in output.err


def test_frozen_gate_requires_complete_review_and_zero_critical_errors():
    tasks = json.loads(report.MATRIX.read_text())["tasks"]
    rows = [
        attempt(t["id"], "pass" if t["expected_support"] == "supported" else "disclosed")
        for t in tasks
    ]

    def passed(attempts):
        result = report.summarize(study(client("one", attempts)))
        return result["clients"][0]["runs"][0]["conditions"]["mcp"]["frozen_quality_gate_passed"]

    assert passed(rows)
    assert not passed(rows[1:])
    for outcome in ("critical", "ungraded"):
        assert not passed([attempt(outcome=outcome), *rows[1:]])
    rows[0]["outcome"] = rows[1]["outcome"] = "fail"
    assert passed(rows)
    rows[2]["outcome"] = "fail"
    assert not passed(rows)
