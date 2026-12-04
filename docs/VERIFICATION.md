# Verification

## v0.4.0 candidate — 2026-12-03

The [offline candidate record](verification/v0.4.0-candidate-2026-12-03.md)
covers package **0.4.0** from `develop` at `7915f8c`:
- **Suite:** 1,113 offline tests passed, with Ruff and 28 Node policy tests
  clean.
- **Install:** clean wheel installs (core and `viz` on Python 3.12, all report
  extras on Python 3.13) discover 15 tools, and the doctor reports `ok`.

In the #150 review, the installed 0.4.0 wheel exposed 15 tools and passed all
10 live TÜİK tests.

### Live promotion verification — 2026-12-04

The full MCP stdio smoke passed on `develop` at `e5d569f` (the #150 merge),
using Python 3.14.0 and an installed 0.4.0 wheel whose 90 package files matched
that commit byte for byte.

```bash
TUIK_MIN_INTERVAL_SECONDS=2 python scripts/live_smoke.py --output /tmp/v0.4.0-live-smoke.json
```

The report returned `status: ok` with 15 tools, all eight search probes,
verified CSV and Excel data flows, and the publication PDF check. Pacing was
2 seconds between requests and 6 seconds between downloads.

## Usage checks and performance — 2026-11-10

The [usage and performance report](verification/usage-performance-2026-11-10.md)
runs 32 usage steps through real MCP stdio with `scripts/usage_perf.py`, on
`develop` plus PR #81 and again with the fixes it led to. Medians of three runs:

- **Checks:** 29 of 32 passed before, 32 of 32 after. The three failures were a
  missing bulletin reported as `malformed_response`, a 222 KB default workbook
  read, and a silent non-matching theme filter.
- **Hybrid search:** warm latency fell from 177–306 ms to 33–34 ms by moving
  highlights to a second lexical request. Rankings are unchanged.
- **Response size:** 615,663 bytes over the 32 steps before, 340,189 after.
- **Memory:** about 1 GB once the embedding model loads, 91 MB without semantic
  search; unchanged.

Offline tests: **757 passed**; **22 real OpenSearch 3.3.2 tests** passed. Numbers
are from one machine with live TÜİK. The
[run reports](verification/usage-performance-2026-11-10.json) are retained.

## MCP vs web vs closed-book benchmark — 2026-11-08

The [benchmark report](verification/mcp-benchmark-2026-11-08.md) asks
`claude-opus-5-5` 10 hard TÜİK questions three times: with only the TÜİK MCP
tools, with only web search and fetch, and with no tools. Answers were graded
against ground truth taken from TÜİK's raw files and bulletins. The scores
were **10 / 8 / 2** out of 10.

- **MCP:** 44 tool calls with no errors. Every number in its answers is in its
  tool output or is a labelled calculation.
- **Web:** found headline figures through news sites but missed revised series.
- **Closed-book:** in 2 of 10 sessions it wrote fake tool calls.

These are single runs graded by a model of the same family, not independent
human review. The MCP server ran from PR #81 (`2243c2e`) with the local hybrid
index. The [evidence JSON](verification/mcp-benchmark-2026-11-08.json) and the
[raw session streams](verification/mcp-benchmark-runs-2026-11-08.jsonl.gz) are
retained.

## Final v0.3.0 candidate — 2026-11-05

Versioned source `4cde23b` prepares package **0.3.0** on accepted `develop`
`c7bbf8d` (#74). The [final candidate report](verification/v0.3.0-final-2026-11-05.md)
records **718 offline tests** on both Python 3.13.5 and 3.14.0, Ruff lint/format,
**28 Node tests**, **21 real OpenSearch 3.3.2 tests**, and a byte-identical
reproduction of the full-corpus AI-reviewed metrics.

The [full-index rebuild](verification/v0.3.0-final-index-2026-11-05.json) contains
all **3,424 frozen metadata documents**. The
[actual full live MCP run](verification/v0.3.0-final-mcp-2026-11-05.json) uses
installed package **0.3.0**, nine discovered tools and normal two-second/six-second
pacing. ASCII indexed discovery resolves the same flow ID through verified CSV
rows; portal, Excel, PDF, inspection and filter paths also pass. The owned UUID
index was deleted; the application alias and crawl state were unchanged.
The remaining **5 live contracts passed** separately, with
[retained JUnit](verification/v0.3.0-final-live-contracts-2026-11-05.xml).

A [clean base-only wheel installation](verification/v0.3.0-final-wheel-2026-11-05.json)
outside the repository verifies version 0.3.0, both console entry points,
nine tools, query/search schemas, invalid inputs and packaged schema-2 assets
without the optional chart/search-client dependencies. Candidate acceptance
does not imply publication: follow the [release checklist](RELEASE_0.3.0.md)
for teammate review, green CI, protected promotion, tag and release assets.

## Full-metadata relevance and MCP acceptance — 2026-11-05

The [full #20 report](verification/issue-20-full-corpus-2026-11-05.md) retains
**3,424 documents**, all five systems' rankings, **1,390 reviewed AI pairs**,
**667 real MCP source calls**, 55 documented revisions and exact reproduction.
`score-ai --require-reviewed` passes with zero unjudged returned slots. The
multi-field + synonyms default is retained: nDCG@10 **0.7304**, versus **0.6984**
for built-in Turkish and **0.6762** for synonym-free multi-field. Built-in Turkish
has better MRR; corpus boundaries, contextual matches and AI limitations remain
explicit. There are zero human pairs and no applicable κ.

Python 3.14 offline verification: **718 passed, 21 skipped, 6 deselected**.
Ruff lint/format and **28 Node tests** passed. The runtime candidate's
[five CI checks](https://github.com/ByRock010/TUIK-Data-MCP-Server/actions/runs/41979820417)
passed, including Python 3.12/3.13, Docker and real OpenSearch 3.3.2 contracts.
The remaining **5 live contracts passed**, and the separately executed
[full real MCP smoke](verification/search-full-live-smoke-2026-11-05.json) passed
with nine tools, PDF/Excel/CSV reads and ASCII indexed discovery through verified
CSV rows. Its owned UUID index contained all 3,424 documents and was deleted
afterwards; the application alias was not changed.

The full crawl exposed and now covers overlapping listing pages, repeated format
entries in many-file bulletins, and historical series links without display titles.
The [retained failed attempts](verification/search-full-collection-errors-2026-11-05.json)
never advanced state. Package 0.2.0 remains unchanged; v0.3.0 release preparation,
reviewed promotion and publication follow the [release checklist](RELEASE_0.3.0.md).

## Source-checked AI baseline — 2026-11-04

The owner-requested [AI evaluation method](adr/0004-ai-relevance-evaluation.md)
uses one assessment followed by a source-checked sequential review. The
[dated #11 report](verification/issue-11-ai-source-review-2026-11-04.md) records
**416 actual MCP calls**, all **48** live portal query replays, **345** resolved
resources, explained archival fallbacks and three nonempty exact-filter queries
with matching inspect/data snapshots. All **917** pooled pairs were reviewed;
**11** grades changed with documented source reasons. AI portal/literal nDCG@10
is **0.8555 / 0.1661** on their respective corpora. There are zero human judge
pairs; independent human validation is not claimed and κ is not applicable.

The complete AI source-review check passes and the first-pass labels remain
unchanged. Python **3.14.0** offline verification passed **674 tests**, with
**21 skipped / 6 deselected**; Ruff and **28 Node tests** passed. Local OpenSearch
was unavailable; the existing 342-flow variant results remain a pilot and #20's
full-corpus comparison is still required. See the [release checklist](RELEASE_0.3.0.md).

## Historical first AI pilot and human handoff — 2026-11-04

This first-pass record predates the adopted AI method and source review above.

The [dated #11/#20 report](verification/issue-11-20-ai-pilot-2026-11-04.md)
records single-AI metadata relevance grades for **917** pooled query–document
pairs, with per-query rationale, source fingerprints and reproducible metrics.
On the shared 342-flow subset, preliminary nDCG@10 is **0.6357** (built-in Turkish),
**0.6193** (multi-field) and **0.7332** (with synonyms). These are AI pilot scores,
not independent human findings or a full-corpus comparison. κ is undefined and
the human release gate stays unsatisfied. No production default was changed.

Blank spreadsheet judge exports and validated imports support the human study;
strict human scoring fails until labels/adjudication are complete. The offline
suite passed **653 tests**, Ruff passed and **28 Node tests** passed. Local
OpenSearch checks were skipped with the Docker daemon unavailable. See the
[release checklist](RELEASE_0.3.0.md) for the remaining human/full-corpus gates.

## Indexed MCP development increment — 2026-11-03

The #29 acceptance path now checks real indexed discovery → stable resource
resolution → verified bounded CSV rows, rejecting literal/portal fallbacks.
The [dated verification](verification/issue-29-2026-11-03.md) records **578 offline
tests** on Python 3.13/3.14, **5 real-cluster tests**, lint/format and **28 Node
tests**, plus a separate live TÜİK run through a UUID-isolated, one-flow OpenSearch
3.3.2 index. The [unaltered live JSON](verification/indexed-live-smoke-2026-11-03.json)
contains the ASCII query, exact flow ID, indexing/source provenance and **2 of
11,564 CSV rows**. The temporary index was deleted after the check.

This is bounded development evidence. Human relevance measurements, full-corpus
acceptance and the final v0.3.0 version/tag are still pending; see the
[release readiness checklist](RELEASE_0.3.0.md). The recorded package version is
0.2.0, not a claim that v0.3.0 has been released.

## Final v0.2.0 candidate — 2026-10-29

The combined accepted implementation at `8e566bf` includes PRs #59 and #60.
The final preparation changes documentation/evidence only. Both Python 3.13.5
and 3.14.0 passed **552 offline tests** (3 optional OpenSearch skips, 6 live
deselections); Ruff and all **28 Node tests** passed. A real eight-tool MCP smoke,
a separate CSV/Excel typed-query/cursor smoke and the remaining **4 live tests**
passed sequentially. Clean wheel installation verified version 0.2.0, both
console entry points, eight tool schemas including nested queries, invalid-input
handling and packaged search assets outside the repository.

See the [final candidate acceptance report](verification/v0.2.0-final-2026-10-29.md),
[eight-tool JSON](verification/v0.2.0-final-mcp-2026-10-29.json) and
[query/cursor JSON](verification/v0.2.0-final-query-2026-10-29.json) for commands,
source snapshots and limitations. Local Docker/OpenSearch runtime checks were
unavailable; required PR CI remains a separate gate. This is candidate evidence,
not a claim of publication. Follow the [release checklist](RELEASE_0.2.0.md) for
reviewed promotion, annotated tag, tagged-source assets and milestone closure.

## v0.2.0 release preparation — 2026-10-29

Release code on `chore/10-prepare-0.2.0` was verified at
`26962864abdc9924d9e48575ed9c33c503a77196`, based on `develop` at `bbd717f`.
This historical report predates the #52 implementation. PR #59 subsequently
merged into `develop` and automatically closed #10 and epic #23. The final
combined-candidate evidence is linked above; promotion/tag publication and
milestone closure follow [the release checklist](RELEASE_0.2.0.md).

- Clean editable installs on Python **3.13.5** and **3.14.0** each passed
  **470 offline tests**, with **3 optional OpenSearch tests skipped** and
  **5 live tests deselected**. Actual MCP stdio discovery/input validation is included.
- Ruff lint/format and all **28 Node policy/automation tests** passed.
- After the smoke, the remaining **4 live tests passed** in 49.85 seconds,
  covering bulletin CSV selection, deep category paths, consecutive paced
  downloads, and CPI/population/labour spreadsheet rows. The full MCP workflow
  was excluded from that pytest command because it had just run separately.
- The final real MCP stdio run started at **15:18:55 Istanbul** (12:18:55 UTC),
  used installed package **0.2.0**, discovered/called **all eight tools** and
  passed eight Turkish portal searches plus publication discovery. Requests were
  spaced two seconds apart; file downloads retained their six-second spacing.
- The smoke explicitly followed `press:58347` → `related_datasets` →
  `flow:DF_SATIS_SEKLI_SATIS_DURUMU_V3+V1.0`: **2 of 4,984 rows** from its verified
  public CSV. It separately selected the actual Excel attachment ID returned by
  `press:57988`, returning **2 of 261 rows**, sheet `Tablo`, with source and SHA-256.
- CSV inspection/filtering on `flow:DF_ALTINSIZ_DTH+V1.0` examined 11,564 rows;
  `Gözlem Sıklığı (M) = Aylık` matched 8,260. Excel inspection/filtering on the
  discovered unemployment table matched 3 rows for `Yıl Year = 2014`.
  Each inspect/query pair retained its source URL, retrieval time and content hash.
- The publication PDF returned page 1 of **17**. The methodology PDF returned
  physical page 3 of **10** and continued on that same page at offset 120, then
  offered offset 240 without changing its retrieval timestamp.
- A wheel and source distribution were built; installing the wheel into a separate,
  clean Python 3.13 environment verified package version 0.2.0, both console entry
  points, all eight MCP tool schemas, invalid-ID handling and packaged search
  analysis/mapping/synonym assets. No repository imports were used for that check.

Evidence: [unaltered final live JSON](verification/v0.2.0-live-2026-10-29.json)
and [dated commands, package checks and limitations](verification/issue-10-2026-10-29.md).
Download URLs are public, rotating source links; reuse the stable IDs instead.
These results are dated observations, not guarantees of future upstream availability.

## Excel/PDF development increment — 2026-10-22

Feature branches for #9 → #6 → #7 add bounded file parsing/caching, Excel rows
through `get_tuik_data` and the seventh tool, `read_tuik_document`. This is
pre-release verification; issue #10 still owns v0.2.0 release/tag closure.

- Offline results and design are recorded in the dated issue reports below.
- A real MCP stdio smoke run passed with all seven tools, eight original Turkish
  queries plus publication discovery, Excel rows and CSV retrieval.
- Publication PDF: 17 pages, first-page Turkish text returned.
- Methodology PDF: 10 pages, physical page 3 returned. A 120-character cap produced
  `next_page: 3, next_offset: 120`; continuation returned offset 120 on that same
  page and advanced its offset to 240, retaining the file retrieval timestamp.
- Separate #6 live acceptance passed for TÜFE (`2025=100`), the XLS-only population
  bulletin (`press:53899`, 82 source rows) and an explicit labour workbook.
- `press:54072` still advertises a first download that returned HTTP 404; this is
  documented as an upstream limitation, not hidden by a fallback to another table.

Evidence: [live report](verification/file-reading-live-2026-10-22.json),
[Excel verification](verification/issue-6-2026-10-22.md),
[PDF/limits verification](verification/issue-7-9-2026-10-22.md),
[design and research](FILE_READING_DESIGN.md),
[23 October demo](MEETING_DEMO_2026-10-23.md).


## Dataset discovery increment — 2026-10-17

Added `search_tuik_datasets` with Turkish text matching, optional exact major-theme
filtering, public-export filtering enabled by default, reusable catalog IDs, and
advertised formats/download links. Discovery and detail share a one-hour catalog
cache and preserve the catalog retrieval timestamp.

- `.venv/bin/pytest -q`: **59 passed, 1 deselected**. New tests cover discovery →
  metadata → CSV retrieval, result ranking/counts, Turkish casing, theme and export
  filters, cache sharing under concurrent requests, fresh-session ID resolution,
  empty catalogs, invalid inputs, and malformed upstream records.
- Ruff lint and format checks passed.
- The full live stdio workflow passed with **all six tools**, all eight original
  Turkish portal queries, bulletin detail, XLS download, themes and classifications.
- The live script now discovers **Altın Hariç Dış Ticaret Hadleri** through the new
  tool and uses its returned ID to retrieve metadata and CSV data. It returned
  `flow:DF_ALTINSIZ_DTH+V1.0`, with **2 of 11,564 rows** and **16 columns**.
- A separate direct catalog check found **510 entries**, **342 advertising exports**.
  Export availability is not verified by discovery; file retrieval still verifies it.

Evidence: [live-verification-2026-10-17.json](live-verification-2026-10-17.json).
No new endpoints, databases, licensing changes or external service connections
were introduced. The original MVP run is preserved below.

## Original MVP — 2026-10-13

Verified on **2026-10-13**, Europe/Istanbul, using Python **3.14.0**, official MCP
SDK **1.30.0**, httpx **0.28.1**, and pytest **9.1.1**. The package requires Python
3.12+; this run did not independently test Python 3.12 or 3.13.

## Executed checks

- Editable installation: `uv pip install --python .venv/bin/python -e '.[dev]'` succeeded.
- `.venv/bin/pytest -q`: **44 passed, 1 deselected**. The deselected test is the
  opt-in network workflow, also available with `pytest -m live`.
- `.venv/bin/ruff check src tests scripts`: passed.
- `.venv/bin/ruff format --check src tests scripts`: passed.
- `.venv/bin/python scripts/live_smoke.py`: **passed**, using an actual MCP client
  and a newly launched stdio server process. This is the same workflow invoked by
  the optional live pytest test; it was executed directly to capture a JSON report.
- All five tools were discoverable and returned structured MCP content.
- Dockerfile provided; image build/run **not verified** because the local Docker
  daemon was not running (`Cannot connect to the Docker daemon`).

Offline tests cover Turkish normalization, query/ID validation, successful and
empty search, metadata, classifications/themes, source provenance, caching and
expiry, bounded data rows, exact filters, unsupported data, timeout/retry handling,
HTTP errors, malformed JSON/CSV, compressed responses, response size limits,
unapproved hosts/redirects, and stdio tool discovery/input validation.

## Verified live searches

Every query returned real results. These are examples, not asserted statistical
values, and the source may subsequently publish revisions.

| Query | Example result |
| --- | --- |
| `işsizlik` | İşsizlik Oranı; Genç İşsizlik Oranı; İşgücü İstatistikleri, Ağustos 2026 |
| `nüfus` | Nüfus İstatistikleri Portalı; Adrese Dayalı Nüfus Kayıt Sistemi Sonuçları, 2025 |
| `enflasyon` | Tüketici Fiyat Endeksi, Eylül 2026 |
| `TÜFE` | Tüketici Fiyat Endeksi, Eylül 2026 |
| `dış ticaret` | Dış Ticaret Endeksleri, Ağustos 2026; Dış Ticaret Hadleri |
| `İstanbul nüfusu` | Belediye Sayısı ve Nüfusu; İl ve Cinsiyete Göre İl/İlçe Merkezi, Belde/ Köy Nüfusu |
| `genç işsizlik` | Genç İşsizlik Oranı; Cinsiyete Göre Genç İşsizlik Oranı |
| `konut satışları` | Konut ve İş Yeri Satış İstatistikleri, Ağustos 2026 |

Search relevance is controlled by TÜİK; a city query can return a nationwide table
with city dimensions. The MVP does not claim to apply geographic filters to search
results or to rank by newest publication.

## Detail and retrieval

- `get_tuik_resource("press:57987")` returned **İşgücü İstatistikleri, Ağustos 2026**,
  metadata and nine advertised downloads. Official source:
  <https://veriportali.tuik.gov.tr/tr/press/57987>.
- A table ID returned by `search_tuik("işsizlik")` yielded
  `status: download_available`; the XLS **İşsizlik Oranı** was fetched successfully
  and verified as an OLE spreadsheet, **71,168 bytes**. Its complete official URL
  and opaque ID are in the JSON report; those links can change.
- `get_tuik_data("flow:DF_ALTINSIZ_DTH+V1.0", limit=2)` returned `status: ok`,
  **16 columns**, **2 rows**, `total_rows: 11564`, and `truncated: true` from the
  official CSV export:
  <https://veriportali.tuik.gov.tr/api/tr/dataflows/DF_ALTINSIZ_DTH%2BV1.0/file/csv>.
  Values remain original strings; no statistical interpretation was tested.
- `list_tuik_themes()` returned **19** major themes with official source URLs.
- `search_tuik_classifications("NACE", limit=3)` returned **NACE Rev.1**,
  **NACE Rev.1.1**, and **NACE Rev.2**, with Classification Server edition URLs.

The full machine-readable evidence is [live-verification.json](live-verification.json).
It is a development report, not a runtime catalog or fallback data source.

## Practical boundaries

These checks establish that the server and verified public operations worked from
this machine at the stated time. They do not establish permanent availability of
TÜİK's frontend-internal API, universal CSV export coverage, or authenticated SDMX
access. The adapter inventory and unsuccessful investigations are recorded in
[TUIK_SOURCES.md](TUIK_SOURCES.md).
