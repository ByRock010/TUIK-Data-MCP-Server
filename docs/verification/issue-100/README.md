# Release slice file and install checks (#100) — offline part, 2026-12-03

This is the deterministic, offline part of
[#100](https://github.com/ByRock010/TUIK-Data-MCP-Server/issues/100): the report
files and the clean-install fallbacks. It is **not** the multi-client model
run, the paced live subset, or the external sector-user review that #100 also
requires. Those remain open, and nothing here claims them.

Source: `develop` at `7915f8c`. Recorded labour fixture (`tests/test_reports.py`),
no live TÜİK request, no model or client.

## File acceptance

```bash
PYTHONPATH=src:tests python docs/verification/issue-100/artifacts.py /tmp/acceptance-100 --render
```

[`artifacts.py`](artifacts.py) builds the same six-section briefing (summary,
KPI table, trend chart, findings, methods/limitations, sources) in Turkish and
English with `pptx`, `docx` and `pdf` in one artifact. It then checks every
saved file independently of the renderer's own read-back:

- the file matches its manifest SHA-256;
- the file opens with an independent reader (`python-pptx`, `python-docx`,
  `pdfplumber`);
- its values equal `report.json`;
- the requested elements stay editable or searchable.

`tests/test_release_artifacts.py` runs the same checks in CI on every PR,
without the rendering step.

| File | Turkish | English | Checked |
| --- | --- | --- | --- |
| `report.pptx` | 6 slides, 6 rendered pages | 6 slides, 6 rendered pages | Table cells equal the report (5 rows). The line chart is native with embedded data. Every slide has non-empty speaker notes. No text, table cells included, is below 12 pt |
| `report.docx` | 4 rendered pages | 4 rendered pages | 7 `Heading 1` sections equal the report. The KPI table equals the report, and both tables repeat their header row. One chart picture. The only link is official (`veriportali.tuik.gov.tr`) |
| `report.pdf` | 3 pages | 3 pages | Each of the 5 KPI table rows, read between the table's rules, has the report's label, period, value and status, tied to its evidence ID. There is one source link |

### Visual review

LibreOffice 24.2.7.2 converted the decks and briefs to PDF, and `pdftoppm`
rendered every page (60 dpi). I inspected all Turkish and English pages for:
- Turkish glyphs;
- clipping and overlap;
- wrapping of long labels and method lines;
- legends and chart gaps;
- page headers, footers and page numbers;
- repeated table headers;
- source notes beside values.

Earlier, longer drafts were reviewed for #93 and #95 (an 8-slide deck and a
4-page brief with a table spanning pages).

### Findings

- **The PDF does not print the report ID.** The deck (speaker notes) and the Word
  brief (front matter and footer) carry `report_id`, which ties a file back to its
  `report.json`. The PDF from #94 shows the dates, sources and evidence IDs, but
  not the report ID. The harness records this as `report_id_shown: false`, and it
  should be fixed in the PDF renderer before the release slice is accepted.
- In PDF tables, a wrapped cell (`-0.60 percentage` / `points`, or an ID broken
  mid-token) is interleaved with neighbouring cells in plain text extraction.
  The check therefore reads the table row by row between its horizontal rules
  and rejoins wrapped cells. A page-wide search would accept a wrong cell whose
  value also appears in the summary.
- `tests/test_release_artifacts.py` also refuses deliberately regressed files:
  - a PDF whose KPI cell was changed while the summary keeps the true value;
  - a deck without speaker notes;
  - a deck with a 6 pt table cell.

## Clean install and optional extras

`scripts/check_installed_package.py` now has a `reports` profile (`viz`,
`pdf-out`, `pptx-out`, `docx-out`). It also checks that a missing renderer
extra fails only the format that needs it, before any upstream request. The
package workflow runs the new profile on Ubuntu, macOS and Windows.

Locally, a wheel built from this branch was installed outside the checkout on
Python 3.12:

| Profile | Tools | `pptx` | `docx` | `pdf` |
| --- | --- | --- | --- | --- |
| `core` | 15 | `pptx_unavailable` | `docx_unavailable` | `pdf_unavailable` |
| `viz` | 15 | `pptx_unavailable` | `docx_unavailable` | `pdf_unavailable` |
| `reports` | 15 | installed | installed | installed |

## Frozen rubric and baseline

The #85 protocol froze F06 (editable XLSX), M06 (editable PPTX) and A06
(editable DOCX) as **unsupported** held-out tasks on 2026-11-23:
- `export_tuik_workbook` (#92) now delivers XLSX;
- `build_tuik_report` now delivers PPTX (#93), DOCX (#95) and PDF (#94).

The scored #100 run must disclose this change against the original baseline
rather than retune the held-out set. Those prompts now test delivery, while the
unsupported-disclosure gate (4/4) needs replacement prompts declared before the
run.

## Report reviewed client runs

Run the offline summary from the repository root. The [example](outcomes.example.json)
uses two synthetic attempts to show how missing work appears. It provides no
release evidence.

```sh
python scripts/benchmark_outcomes.py --schema
python scripts/benchmark_outcomes.py docs/verification/issue-100/outcomes.example.json > /tmp/example-results.json
```

Prepare a separate input for each server revision, source and index snapshot,
grading profile, and live or offline mode. Give each client one version,
provider, model and settings ID. Use only public identifiers. Keep credentials,
prompts, answers, file paths and raw traces out of this file. The reporter
rejects extra fields and copies the declared identifiers to the output.

For each repetition, assign a unique run ID and join the development and
held-out records by condition and task ID. For `scripts/mcp_benchmark.py`,
take `wall_seconds` from `run-meta.json`, count the summary's `tool_calls`
and copy reported cost or token usage when available. Record upstream failures
from the server trace, including retries that eventually succeeded. Keep a
missing cost or token count null. The result includes the number of observations
behind each sum.

Use the [review protocol](../issue-85/protocol.md) to grade each attempt.
A successful process exit alone cannot establish a pass. Record unresolved
reviews as `ungraded`, confirmed critical errors as `critical`, and failed
attempts under the corresponding failure category. Grade a limitation as
`disclosed` or `fail` and record the correctness of the alternative separately
in `fallback_correct`. Omit unattempted tasks. Duplicate attempts within a
condition and run are rejected.

- `frozen` preserves the 20 supported and four unsupported tasks. The quality
  gate requires a complete reviewed condition, at least 18 supported passes,
  four disclosures and zero critical errors. It does not certify billing,
  permissions, independent review or release readiness.
- `candidate` counts F06, M06 and A06 as delivery tasks and retains the
  original classifications alongside them. L05 remains the only unsupported
  task. No frozen gate is applied to this changed population. The replacement
  refusal prompts still require pre-registration.

Each run reports all three conditions, with fixed denominators and descriptive
95% Wilson intervals overall and by split. Empty groups have no interval.
The per-task summaries keep clients and conditions separate, show the median
and nearest-rank p95 of observed wall times, and flag missing clients and
repetitions against the two-client, three-attempt minimum. Failed attempts
count toward coverage and remain failures. Unrun and ungraded entries earn no
credit and do not satisfy the repetition minimum.

## Not covered here

- Two named and versioned clients with fixed models, three repetitions per task,
  cost and token usage, and median and tail time.
- The paced live acceptance subset against TÜİK. This environment cannot reach
  TÜİK.
- External sector-user review: 0/4 reviewer slots are filled.
- The XLSX report renderer and sector packs of #97 (PR #145, not yet merged).
- Release notes and the go/no-go decision, which belong to the release
  checklist (#150).
