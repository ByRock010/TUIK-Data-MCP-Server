"""The MCP vs web vs closed-book benchmark helpers (scripts/mcp_benchmark.py)."""

import csv
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

spec = importlib.util.spec_from_file_location(
    "mcp_benchmark", Path(__file__).parents[1] / "scripts" / "mcp_benchmark.py"
)
benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchmark)


@pytest.mark.parametrize(
    ("token", "spelling"),
    [
        ("8,4", "8.4"),
        ("193.793", "193 bin 793"),
        ("2.967", "2 967"),
        ("31.130", "31 milyar 130"),
        ("25,97", "25 milyar 97"),
    ],
)
def test_number_forms_cover_tuik_spellings(token, spelling):
    assert spelling in benchmark.number_forms(token)


def test_traceable_ignores_years_and_dates_and_reports_computed_values():
    answer = "27.10.2026 bülteni: 2026'da işsizlik %8,4; 2.967 / 35.412 = %8,38."
    evidence = "İşsizlik oranı 8,4 ... işsiz 2 967 bin, işgücü 35 412 bin"
    result = benchmark.traceable(answer, evidence)
    assert result == {"total": 4, "found": 3, "missing": ["8,38"]}


@pytest.mark.parametrize(
    ("answer", "evidence", "found"),
    [
        ("Oran %8,4", "Oran 18,45", 0),  # inside a longer number
        ("Oran %8,4", "Oran 8,45", 0),
        ("Oran %8,4", "Oran 118,4", 0),
        ("Oran %8,4", "Oran %8,4.", 1),  # sentence end
        ("Oran %8,4", '{"Gözlem Değeri":"8,4"}', 1),
        ("193.793 çift", "1.193.793 kişi", 0),
        ("193.793 çift", "193 bin 793 çift", 1),
        ("2.967 bin işsiz", "işsiz 32 967", 0),
        ("kimlik 4567", "id-1234567", 0),  # digits of an identifier
    ],
)
def test_traceable_matches_whole_numbers_only(answer, evidence, found):
    result = benchmark.traceable(answer, evidence)
    assert (result["total"], result["found"]) == (1, found)


def test_relative_output_directory_reaches_the_child_and_failures_set_the_exit_code(
    tmp_path, monkeypatch
):
    # A stand-in for the claude CLI: it must find the MCP config from its own cwd.
    stub = tmp_path / "claude"
    stub.write_text(
        "#!/bin/sh\n"
        'while [ "$#" -gt 0 ]; do [ "$1" = "--mcp-config" ] && config="$2"; shift; done\n'
        'cat "$config" > /dev/null || exit 2\n'
        'case "$PWD" in */tuik-*) echo \'{"type":"result","result":"ok"}\';; *) exit 3;; esac\n'
    )
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "prompts.json").write_text(json.dumps([{"id": "P01", "text": "soru"}]))
    arguments = ["run", "--prompts", "prompts.json", "--out", "bench", "--server", "tuik-mcp"]
    assert benchmark.main(arguments) == 0
    metas = json.loads((tmp_path / "bench" / "run-meta.json").read_text())
    assert [meta["status"] for meta in metas] == [0, 0, 0]
    streams = sorted(path.name for path in (tmp_path / "bench" / "runs").iterdir())
    assert streams == ["closed-P01.jsonl", "mcp-P01.jsonl", "web-P01.jsonl"]
    assert "ok" in (tmp_path / "bench" / "runs" / "mcp-P01.jsonl").read_text()
    # A child that fails makes the harness exit non-zero.
    stub.write_text("#!/bin/sh\nexit 2\n")
    assert benchmark.main([*arguments, "--conditions", "closed"]) == 1


def test_summarize_run_extracts_calls_errors_cost_and_answer(tmp_path):
    events = [
        {"type": "system", "subtype": "init", "model": "fixture-model",
         "claude_code_version": "2.1.284"},
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "a", "name": "mcp__tuik__search_tuik",
             "input": {"query": "işsizlik"}},
            {"type": "tool_use", "id": "b", "name": "mcp__tuik__get_tuik_data",
             "input": {"resource_id": "x"}},
        ]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "a",
             "content": [{"type": "text", "text": "oran 8,4"}]},
            {"type": "tool_result", "tool_use_id": "b",
             "content": '{"status":"error","code":"invalid_filters"}'},
        ]}},
        {"type": "result", "result": "Oran %8,4 oldu.", "num_turns": 3, "duration_ms": 2500,
         "total_cost_usd": 0.12, "stop_reason": "end_turn", "is_error": False, "subtype": "success",
         "usage": {"input_tokens": 100, "output_tokens": 40}},
    ]  # fmt: skip
    path = tmp_path / "mcp-P01.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in events) + "\nnot json\n")
    run = benchmark.summarize_run(path)
    assert (run["condition"], run["id"]) == ("mcp", "P01")
    assert [c["name"] for c in run["tool_calls"]] == [
        "mcp__tuik__search_tuik",
        "mcp__tuik__get_tuik_data",
    ]
    assert run["tool_errors"] == 1 and run["cost_usd"] == 0.12 and run["duration_s"] == 2.5
    assert run["numbers"] == {"total": 1, "found": 1, "missing": []}
    assert (run["client_version"], run["model"], run["result_subtype"]) == (
        "2.1.284",
        "fixture-model",
        "success",
    )
    assert run["usage"] == {"input_tokens": 100, "output_tokens": 40}


def test_conditions_expose_only_their_tools(tmp_path):
    mcp = benchmark.condition_args("mcp", tmp_path)
    web = benchmark.condition_args("web", tmp_path)
    closed = benchmark.condition_args("closed", tmp_path)
    assert mcp[mcp.index("--tools") + 1] == "" and "mcp__tuik__*" in mcp
    assert web[web.index("--tools") + 1] == "WebSearch,WebFetch"
    assert closed[closed.index("--tools") + 1] == "" and "--allowedTools" not in closed
    assert str(tmp_path / "empty-mcp.json") in web and str(tmp_path / "empty-mcp.json") in closed


def test_unknown_condition_is_rejected():
    with pytest.raises(SystemExit):
        benchmark.main(["run", "--prompts", "p.json", "--out", "o", "--conditions", "mcp,gpt"])


def test_budgeted_runs_check_support_and_use_separate_empty_directories(tmp_path, monkeypatch):
    prompts = tmp_path / "prompts.json"
    prompts.write_text(json.dumps([{"id": "A", "text": "one"}, {"id": "B", "text": "two"}]))
    out = tmp_path / "output"
    arguments = [
        "run", "--prompts", str(prompts), "--out", str(out), "--conditions", "closed",
        "--workers", "1", "--timeout", "120", "--max-budget-usd", "0.75",
    ]  # fmt: skip
    (tmp_path / "CLAUDE.md").write_text("Never read me")
    monkeypatch.setattr(benchmark, "ROOT", tmp_path)
    runs = []
    supports = False

    def fake_run(command, **options):
        if command == ["claude", "--help"]:
            output = "--max-budget-usd --bare --setting-sources" if supports else "--max-budget-usd"
            return benchmark.subprocess.CompletedProcess(command, 0, stdout=output)
        cwd = Path(options["cwd"])
        assert not list(cwd.iterdir())
        assert tmp_path not in cwd.resolve().parents
        assert "--bare" in command
        assert command[command.index("--setting-sources") + 1] == ""
        assert cwd not in runs
        runs.append(cwd)
        (cwd / "generated-file").touch()
        assert command[command.index("--max-budget-usd") + 1] == "0.75"
        assert options["timeout"] == 120
        return benchmark.subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(benchmark.subprocess, "run", fake_run)
    monkeypatch.setattr(benchmark, "run_tree", lambda c, **o: fake_run(c, **o).returncode)
    assert benchmark.main(arguments) == 2
    assert not out.exists() and not runs

    supports = True
    assert benchmark.main(arguments) == 0
    assert len(runs) == 2 and all(not path.exists() for path in runs)
    meta = json.loads((out / "run-meta.json").read_text())
    assert [r["max_budget_usd"] for r in meta] == [0.75, 0.75]
    assert benchmark.main(arguments) == 2
    assert len(runs) == 2


@pytest.mark.parametrize("amount", ["0", "-1", "nan", "inf", "unknown"])
def test_invalid_budget_is_rejected(amount):
    with pytest.raises(benchmark.argparse.ArgumentTypeError):
        benchmark.positive_dollars(amount)


def scored_args(tmp_path, count=2):
    prompts = tmp_path / "prompts.json"
    prompts.write_text(json.dumps([{"id": f"A{i}", "text": "test"} for i in range(count)]))
    return [
        "run", "--scored", "--prompts", str(prompts), "--conditions", "closed",
        "--out", str(tmp_path / "output"), "--timeout", "120", "--max-budget-usd", "0.60",
    ]  # fmt: skip


def test_scored_preflight_refuses_without_guard_headroom_or_capacity(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("no client or guard should launch")

    monkeypatch.setattr(benchmark.subprocess, "run", unexpected)
    monkeypatch.setattr(benchmark, "run_tree", unexpected)
    args = scored_args(tmp_path)
    assert benchmark.main(args) == 2
    guard = ["--budget-guard", str(Path(benchmark.sys.executable).resolve())]
    assert benchmark.main([*args, *guard, "--max-budget-usd", "0.75"]) == 2
    assert benchmark.main([*args, *guard, "--timeout", "121"]) == 2
    assert benchmark.main([*args, *guard, "--conditions", "closed,closed"]) == 2
    assert benchmark.main([*scored_args(tmp_path, 73), *guard]) == 2
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize(
    ("code", "cost", "subtype", "expected"),
    [
        (1, None, None, 1),
        (0, None, "success", "invalid_or_excess_cost"),
        (0, 0.76, "success", "invalid_or_excess_cost"),
        (0, 0.62, "error_max_budget_usd", "client_error"),
        (0, 0.61, "success", 0),
    ],
)
def test_scored_jobs_only_launch_through_guard_and_stop_on_error(
    tmp_path, monkeypatch, code, cost, subtype, expected
):
    guard = str(Path(benchmark.sys.executable).resolve())
    calls = []

    def fake_run(command, **options):
        assert command[:7] == [guard, "--run-usd", "0.75", "--client-usd", "54", "--", "claude"]
        assert "--bare" in command
        calls.append(command)
        if subtype:
            event = {
                "type": "result",
                "total_cost_usd": cost,
                "subtype": subtype,
                "is_error": False,
            }
            options["stdout"].write(json.dumps(event))
        return benchmark.subprocess.CompletedProcess(command, code)

    monkeypatch.setattr(benchmark, "supports_budget", lambda: True)
    monkeypatch.setattr(benchmark, "run_tree", lambda c, **o: fake_run(c, **o).returncode)
    assert benchmark.main([*scored_args(tmp_path), "--budget-guard", guard]) == int(expected != 0)
    metas = json.loads((tmp_path / "output" / "run-meta.json").read_text())
    assert len(calls) == len(metas) == (2 if expected == 0 else 1)
    assert metas[0]["status"] == expected and metas[0]["scored"]


def test_checkout_local_temp_root_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(benchmark, "ROOT", tmp_path)
    monkeypatch.setattr(benchmark.tempfile, "gettempdir", lambda: str(tmp_path / "tmp"))
    assert benchmark.main(scored_args(tmp_path) + ["--budget-guard", benchmark.sys.executable]) == 2
    assert not (tmp_path / "output").exists()


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups")
def test_scored_timeout_stops_the_client_the_guard_launched(tmp_path, monkeypatch):
    # A guard that launches the client as its own child and waits, as a real guard does.
    # The client ignores SIGTERM, so the runner must escalate before recording the timeout.
    pids = tmp_path / "pids"
    guard = tmp_path / "guard"
    guard.write_text(
        "#!/bin/sh\n"
        "sh -c 'trap \"\" TERM; while :; do sleep 0.1; done' &\n"
        f'echo "$$ $!" > "{pids}"\n'
        "wait\n"
    )
    guard.chmod(0o755)
    monkeypatch.setattr(benchmark, "supports_budget", lambda: True)
    monkeypatch.setattr(benchmark, "TERM_GRACE", 0.5)
    arguments = [*scored_args(tmp_path), "--budget-guard", str(guard), "--timeout", "1"]
    start = time.monotonic()
    assert benchmark.main(arguments) == 1
    assert time.monotonic() - start < 10
    metas = json.loads((tmp_path / "output" / "run-meta.json").read_text())
    assert [meta["status"] for meta in metas] == ["timeout"]  # the batch stops after it
    guard_pid, client_pid = map(int, pids.read_text().split())
    assert not alive(guard_pid) and not alive(client_pid)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups")
def test_a_tree_that_outlives_the_kill_is_reported(tmp_path, monkeypatch):
    process = benchmark.subprocess.Popen(["sleep", "30"], start_new_session=True)
    monkeypatch.setattr(benchmark, "TERM_GRACE", 0.1)
    monkeypatch.setattr(benchmark, "EXIT_WAIT", 0.1)
    monkeypatch.setattr(benchmark, "_group_alive", lambda group: True)
    try:
        with pytest.raises(benchmark.TreeNotStopped):
            benchmark.stop_tree(process)
    finally:
        process.kill()
        process.wait()


@pytest.mark.parametrize("failure", ["exit_code", "launch", "kill_timeout", "guard_timeout"])
def test_windows_cleanup_failure_is_not_reported_as_confirmed_timeout(monkeypatch, failure):
    monkeypatch.setattr(benchmark, "os", SimpleNamespace(name="nt"))
    command = ["guard"]
    guard = Mock(pid=42)
    guard.wait.side_effect = [
        subprocess.TimeoutExpired(command, 1),
        subprocess.TimeoutExpired(command, benchmark.EXIT_WAIT)
        if failure == "guard_timeout"
        else 1,
    ]
    monkeypatch.setattr(benchmark.subprocess, "Popen", Mock(return_value=guard))
    kill = ["taskkill", "/F", "/T", "/PID", "42"]
    calls = []

    def run_taskkill(args, *, check=False, timeout=None, **_kwargs):
        calls.append((args, timeout))
        if failure == "launch":
            raise FileNotFoundError("taskkill")
        if failure == "kill_timeout":
            raise subprocess.TimeoutExpired(args, timeout)
        result = subprocess.CompletedProcess(args, int(failure == "exit_code"))
        if check:
            result.check_returncode()
        return result

    monkeypatch.setattr(benchmark.subprocess, "run", run_taskkill)
    with pytest.raises(benchmark.TreeNotStopped):
        benchmark.run_tree(command, cwd=".", stdout=None, timeout=1)
    assert calls == [(kill, benchmark.EXIT_WAIT)]


@pytest.mark.skipif(sys.platform != "win32", reason="requires Windows taskkill and tasklist")
def test_windows_timeout_stops_the_client_the_guard_launched(tmp_path):
    guard = (
        "import subprocess, sys\n"
        "client = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(15)'])\n"
        "print(client.pid, flush=True)\n"
        "client.wait()\n"
    )
    pids = tmp_path / "client.pid"
    with pids.open("w", encoding="utf-8") as stream, pytest.raises(subprocess.TimeoutExpired):
        benchmark.run_tree(
            [sys.executable, "-c", guard], cwd=str(tmp_path), stdout=stream, timeout=4
        )
    child_pid = int(pids.read_text(encoding="utf-8"))
    tasks = subprocess.run(
        ["tasklist", "/FI", f"PID eq {child_pid}", "/FO", "CSV", "/NH"],
        check=True,
        capture_output=True,
        timeout=10,
    )
    rows = csv.reader(tasks.stdout.decode("ascii", errors="replace").splitlines())
    assert all(len(row) < 2 or row[1] != str(child_pid) for row in rows)
