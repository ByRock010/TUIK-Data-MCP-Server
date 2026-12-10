"""Summarize reviewed sector benchmark attempts offline (#85, #100)."""

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

MATRIX = Path(__file__).resolve().parents[1] / "docs/verification/issue-85/tasks.json"
CONDITIONS = ("mcp", "web", "closed")
NEW_EXPORTS = {"F06", "M06", "A06"}
Name = Annotated[str, Field(min_length=1, max_length=128)]
Count = Annotated[int, Field(ge=0)]
Amount = Annotated[float, Field(ge=0)]


class Record(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )


class Attempt(Record):
    id: Name
    condition: Literal["mcp", "web", "closed"]
    outcome: Literal[
        "pass",
        "fail",
        "disclosed",
        "critical",
        "timeout",
        "budget_stop",
        "provider_error",
        "upstream_error",
        "ungraded",
    ]
    fallback_correct: bool | None = None
    wall_seconds: Amount
    calls: Count
    upstream_failures: Count
    cost_usd: Amount | None = None
    tokens: Count | None = None


class Run(Record):
    run_id: Name
    attempts: list[Attempt]


class Client(Record):
    client: Name
    client_version: Name
    provider: Name
    model: Name
    settings_id: Name
    runs: list[Run] = Field(min_length=1)


class Study(Record):
    profile: Literal["frozen", "candidate"]
    mode: Literal["offline", "live"]
    server_sha: Name
    source_snapshot: Name
    index_snapshot: Name
    clients: list[Client] = Field(min_length=1)


def score(successes, total):
    """Two-sided 95% Wilson score interval, including zero and perfect scores."""
    result = {"successes": successes, "total": total, "wilson_95": None}
    if total:
        z = 1.959963984540054
        p = successes / total
        center = successes + z**2 / 2
        offset = z * math.sqrt(total * p * (1 - p) + z**2 / 4)
        result["wilson_95"] = [
            round((center + delta) / (total + z**2), 6) for delta in (-offset, offset)
        ]
    return result


def metrics(attempts):
    seconds = sorted(a.wall_seconds for a in attempts)
    result = {
        "observed": len(seconds),
        "median_seconds": round(median(seconds), 6) if seconds else None,
        "p95_seconds": seconds[math.ceil(0.95 * len(seconds)) - 1] if seconds else None,
        "calls": sum(a.calls for a in attempts),
        "upstream_failures": sum(a.upstream_failures for a in attempts),
        "outcomes": dict(Counter(a.outcome for a in attempts)),
    }
    for key in ("cost_usd", "tokens"):
        values = [getattr(a, key) for a in attempts if getattr(a, key) is not None]
        result[key] = {"reported": len(values), "sum": sum(values) if values else None}
    return result


def summarize_condition(tasks, observed):
    outcomes = {id_: a.outcome for id_, a in observed.items()}
    missing = sorted(tasks.keys() - observed.keys())
    result = {
        "missing": missing,
        "metrics": metrics(list(observed.values())),
        "tasks": {
            i: observed[i].model_dump(exclude={"id", "condition"})
            if i in observed
            else {"outcome": "unrun"}
            for i in tasks
        },
    }
    for split in ("all", "development", "held_out"):
        subset = {i: t for i, t in tasks.items() if split == "all" or t["split"] == split}
        supported = [i for i, t in subset.items() if t["support"] == "supported"]
        unsupported = subset.keys() - set(supported)
        result[split] = {
            "supported": score(sum(outcomes.get(i) == "pass" for i in supported), len(supported)),
            "disclosure": score(
                sum(outcomes.get(i) == "disclosed" for i in unsupported), len(unsupported)
            ),
            "fallback": score(
                sum(i in observed and observed[i].fallback_correct is True for i in unsupported),
                len(unsupported),
            ),
        }
    # Only the original matrix has a pre-registered 18/20 and 4/4 gate.
    if all(t["support"] == t["baseline"] for t in tasks.values()):
        result["frozen_quality_gate_passed"] = (
            not missing
            and not {"ungraded", "critical"}.intersection(outcomes.values())
            and result["all"]["supported"]["successes"] >= 18
            and result["all"]["disclosure"]["successes"] == 4
        )
    return result


def summarize(study):
    matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
    tasks = {}
    for item in matrix["tasks"]:
        key = item["id"]
        support = item["expected_support"]
        if study.profile == "candidate" and key in NEW_EXPORTS:
            support = "supported"
        tasks[key] = {
            "split": item["split"],
            "baseline": item["expected_support"],
            "support": support,
        }

    result = study.model_dump(exclude={"clients"})
    result.update(source_cutoff=matrix["source_cutoff"], tasks=tasks, clients=[])
    result["client_shortfall"] = max(0, 2 - len(study.clients))
    run_ids = set()
    names = set()
    for client in study.clients:
        if client.client.casefold() in names:
            raise ValueError("Duplicate client name")
        names.add(client.client.casefold())
        entry = client.model_dump(exclude={"runs"})
        entry["runs"] = []
        by_task = {(c, i): [] for c in CONDITIONS for i in tasks}
        for run in client.runs:
            if run.run_id in run_ids:
                raise ValueError("Duplicate run ID")
            run_ids.add(run.run_id)
            grouped = {c: {} for c in CONDITIONS}
            for a in run.attempts:
                group = grouped[a.condition]
                if a.id not in tasks or a.id in group:
                    raise ValueError("Unknown task or duplicate attempt within one condition")
                supported = tasks[a.id]["support"] == "supported"
                if supported and (a.outcome == "disclosed" or a.fallback_correct is not None):
                    raise ValueError("A supported task requires delivery grading")
                if not supported and a.outcome == "pass":
                    raise ValueError("Grade limitation disclosure separately from fallback")
                if a.fallback_correct is not None and a.outcome not in {
                    "disclosed",
                    "fail",
                    "critical",
                }:
                    raise ValueError("Only a reviewed answer can receive a fallback grade")
                group[a.id] = a
                by_task[a.condition, a.id].append(a)
            conditions = {c: summarize_condition(tasks, group) for c, group in grouped.items()}
            entry["runs"].append({"run_id": run.run_id, "conditions": conditions})
        entry["by_condition"] = {}
        for c in CONDITIONS:
            per_task = {}
            for i in tasks:
                attempts = by_task[c, i]
                per_task[i] = metrics(attempts)
                per_task[i]["unrun"] = len(client.runs) - len(attempts)
                if tasks[i]["support"] == "supported":
                    graded = sum(a.outcome != "ungraded" for a in attempts)
                    per_task[i]["repetitions_needed"] = max(0, 3 - graded)
            entry["by_condition"][c] = per_task
        result["clients"].append(entry)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="?", help="Reviewed JSON file")
    parser.add_argument("--schema", action="store_true", help="Print the input JSON Schema")
    args = parser.parse_args(argv)
    if args.schema:
        output = Study.model_json_schema()
    else:
        if not args.input:
            parser.error("Supply a reviewed JSON file or --schema")
        try:
            output = summarize(Study.model_validate_json(args.input.read_bytes()))
        except ValidationError as exc:
            # The rejected input could contain a raw client trace or credentials.
            print(
                f"Invalid study ({exc.error_count()} validation errors). See --schema.",
                file=sys.stderr,
            )
            return 2
        except (ValueError, OSError) as exc:
            print(f"Cannot summarize study: {exc}", file=sys.stderr)
            return 2
    print(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
