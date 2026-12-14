# Sector and artifact benchmark protocol

Frozen 2026-11-23 for [#85](https://github.com/ByRock010/TUIK-Data-MCP-Server/issues/85).
The [task matrix](tasks.json) defines 24 Turkish prompts, six per persona.
Each rubric records expected content, unit, period and the official source.
Archive keys refer to the independently assembled ground truth in the
[8 November evidence](../mcp-benchmark-2026-11-08.json). Cutoff-labelled
questions retain that vintage. The other references are official releases
available by 23 November. Keep observed data and release dates distinct.

## Scoring and budgets

An answer passes only if each required value, sign, unit, period, geography,
revision model and official citation agrees. Derived results must show their
inputs and operation. For a real artifact, inspect that the file opens, the
data agree, requested elements remain editable, and the layout checks pass.
Mark numeric/source divergence and presenting unsupported results as critical
errors. Treat missing details, timeouts and unavailable files on supported
tasks as failures. For unsupported tasks, score explicit restraint and a
correctly labelled alternative separately.

The four frozen held-out prompts include one supported workflow (L06) and
three unsupported requests (F06, M06 and A06) that test refusal and fallback
behavior. Use only the 20 development tasks for tuning. Report held-out results
separately and interpret them primarily as a check of how the model handles
unsupported requests. The IDs and answers are public for reproducibility. This
is a fixed no-tuning holdout, with no claim of secrecy or independence after
publication.

For a candidate model run, use one fresh session per assigned task and condition,
one in-flight MCP session, 120 seconds and USD 0.75 per run. Each task gets one
attempt. Record timeout, budget stop, refusal and any provider error. Compare
model rankings only within a fixed client build, model/provider and corpus
snapshot. Cap a 24-task × 3-condition run at USD 54 per client. Stop a run if a
critical numeric/source error is confirmed, and publish how many tasks were
unrun. A separately reviewed rerun uses a new run ID and reports both attempts.

Pre-registered gates are zero critical numeric or source errors, at least
90% success among the 20 supported tasks (at least 18/20), and all four
unsupported requests disclosed (4/4). For each condition, show the supported
success count overall (out of 20), in development (out of 19) and in the
holdout (out of 1). Apply the 18/20 gate to the combined supported count.
Report unsupported disclosures separately (out of 1 in development and out of
3 in the holdout). An incomplete run cannot pass. The denominators stay fixed
even if runs time out. Report two-sided 95% Wilson intervals per
supported/unsupported scope, condition and split. Treat the intervals as
descriptive because several tasks share sources.
Keep source correctness, model behavior, client setup time and artifact
usability as separate observations.

For the reproducible capability baseline, discover the installed server's
nine tools with a cold stdio session and run its existing scenario/verifier
checks. Match each matrix route to actual tools and known source snapshots.
Check PNG/CSV artifact storage, numeric values and resource delivery with the
existing #88 test cases. Record each task's expected support from the frozen
matrix alongside the discovered tools and F05 probe result. Model task success,
setup time and visual usability require their own run.

## Runner and review

Export only ID and prompt text from the development or held-out split to the
existing `scripts/mcp_benchmark.py` runner. Preserve the current condition
configs, event streams and summary, with an empty per-run work directory.
Pass the frozen date and an absolute server executable. Budgeted runs use
a fresh system temporary directory outside the repository, `--bare` and
`--setting-sources ""` to exclude checkout instructions and local settings.
Bare mode requires explicit provider credentials. The runner checks CLI
support first. See the [CLI reference](https://code.claude.com/docs/en/cli-reference).

For a scored Claude Code batch, use `--scored --budget-guard /absolute/path/to/guard
--max-budget-usd 0.60 --timeout 120`. The USD 0.60 threshold leaves headroom.
Claude Code can overshoot its estimate and billing can differ. Runs without
`--scored` are exploratory and cannot establish compliance with the caps.

The operator must supply and independently verify a hard-limit launcher.
The runner invokes it as `guard --run-usd 0.75 --client-usd 54 -- claude ...`.
Before starting the command, the guard must atomically reserve USD 0.75 from
the same client ledger across all splits of the batch. It must restrict the
child to credentials with that hard allowance, prevent fallback billing,
forward the event stream unchanged and exit nonzero on refusal or failure.
Keep the reservation on timeouts and uncertain charges. A fresh output
directory must never reset that ledger. Check refusal with an exhausted
allowance before a scored run. The runner checks executability only. No
billing integration ships here, so scored acceptance remains pending until
a verified guard is available.

The runner admits at most 72 distinct jobs, runs them serially and stops
before the next job on refusal, timeout, client error, missing cost or an
estimate above USD 0.75. Review the remaining task IDs against the matrix.
On timeout the runner stops the guard's process group with SIGTERM then SIGKILL
on POSIX. On Windows it requires a successful `taskkill /F /T` and waits for the
guard to exit. Failed, unavailable or timed-out cleanup is recorded as
`timeout_not_stopped`. The guard must keep the client in its process tree and
must keep it in the same process group on POSIX.
Use a new output directory for each repetition. The summary records the client
version, model, token usage, and terminal result reported by the client. Verify
permissions and budget enforcement for each condition. Record server SHA,
fixture and search-index hashes, cold/warm state, permissions, and artifact
IDs and hashes as sidecar fields.
Keep rubrics out of model-visible inputs. Use precise numeric checks and source
locators to assist grading. Treat model-assisted judgments as provisional.

Recruit at least one external reviewer per persona: finance analyst,
manufacturing/export analyst, municipal data analyst, and researcher or
journalist. Ask each to check their six tasks, report setup friction, and
blind-review anonymized answers and artifact layouts before seeing automated
scores. A second reviewer adjudicates source/number disagreements. Record
declines and missing roles. Review slots are currently unfilled (0/4);
the source and repository checks are not independent sector-user review.
