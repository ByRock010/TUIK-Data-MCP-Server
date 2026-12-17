# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Public MCP deployments can opt in to lexical OpenSearch through
  `TUIK_OPENSEARCH_URL` and fall back to catalog or portal search on failure.

- Three pinned sector briefing packs share a report bundle across XLSX, PPTX
  and PDF. Select Turkish or English and a validated institutional theme.
  `build_tuik_report(xlsx=true)` adds editable evidence and source tables (#97).
  `scripts/replay_sector_briefing.py` rebuilds every example offline from the
  retained official responses and keeps their recorded retrieval times.
  The public HTTP server also exposes the `sector_briefing` prompt.

- Opt-in TÜİK file prefetch after discovery and at server startup. Reuse the
  paced download path, retain original source provenance and keep speculative
  files inside the existing byte budget (#170).

- Export the 2025 ADNKS province population as a Turkish PNG or SVG map from
  the regional comparison command. Include exact values, the İBBS–HDX
  crosswalk and the attributed HDX boundary snapshot (#107).

- Summarize reviewed sector benchmark runs by client, condition and task.
  The [offline reporter](docs/verification/issue-100/README.md#report-reviewed-client-runs)
  tracks missing attempts, costs and upstream failures against the frozen
  matrix and the current file delivery capabilities (#100).

- Audit Natural Earth and OCHA HDX against the 81-province crosswalk and record
  a bounded HDX geometry candidate for the #107 choropleth decision.

### Changed

- PDF reports are reproducible: the same `report.json` renders the same bytes,
  with or without `SOURCE_DATE_EPOCH`, and the document dates are the report's
  latest source retrieval time instead of the render time, as in the PowerPoint
  and Word outputs.

- Serve all fifteen tools and the `tuik-artifact://` resource from the anonymous
  public HTTP server. Saved artifacts live in one shared, unguessable-ID store that
  expires after six hours. One data-reading, analysis, chart or report call runs at
  a time, with 150 such calls and 40 saves per day. The public image installs the
  chart and report extras.

### Fixed

- Server instructions point questions about a series over a period (CPI, labour
  force) to `get_tuik_observations`: list the reviewed recipes, then read one
  with `period_from`/`period_to`.

- Indexed search no longer ranks short titles that share one common word above
  documents about the whole query: `işsizlik oranı` listed "Emisyon Değişim
  Oranı" first. Multi-word queries add a clause that only documents matching
  every word (or a multi-word synonym's expansion) satisfy. Equal lexical scores
  now list the newest release first instead of the oldest ID. On the frozen
  2026-11-05 corpus, lexical nDCG@10 rose from 0.6823 to 0.7690 (method in
  [search evaluation](docs/SEARCH_EVALUATION.md#all-words-coverage-and-newest-first-ties-2026-12-17)).

- Public saves now return an HTTPS `url` for every file and the manifest, served at
  `/artifacts/<artifact_id>/<name>` until the six-hour expiry, as the server
  instructions promised. Before, only `tuik-artifact://` URIs came back, so clients
  without `resources/read` could not get the files.

- Reports, observations and calculations cite the official data browser or
  bulletin page as `source_url`. The portal answers the CSV export with
  "Erişim engellendi" outside a browser, so that address moves to `file_url`.

- Sector briefing labels say what each value is: the unemployment gap row is
  "İşsizlik oranının yıllık farkı" instead of repeating the rate's label, and the
  Ankara pack's title names the male population.

- Tool error payloads (`status: error`) now set the MCP `isError` flag, so
  clients that read only the flag no longer treat failed calls as successes.
  Rejected report specs still return as non-errors.

- Turkish reports read cleanly: evidence status shows as `geçerli`, sources
  carry TÜİK's own title and recipe notes appear in Turkish, times show to the
  minute in UTC, table IDs elide only the middle of the digest, and annual
  values no longer get a seasonal-adjustment caveat. PDF charts use round,
  evenly spaced gridlines with the unit on each label. `report.json` keeps
  machine values.

- Give heavy public HTTP calls a 90-second deadline instead of 30 seconds, so
  reports with PDF or Word output finish on Render's free instance. Other
  requests keep the 30-second deadline.

- Follow the portal's new file links (`/api/tr/data/<kind>/<id>/download`)
  and dataflow IDs (`DF_X,1.0`). Bulletin file and `flow:` IDs stay the same,
  so pinned reports resolve again. In live lookups one malformed catalog
  entry is now left out instead of failing the whole dataflow catalog, while
  full index rebuilds still abort before the alias moves; dataset search warns how
  many were left out, and schema errors name the failing field. Live TÜİK
  contracts now run daily instead of weekly.

- Preserve the authenticated hosted worker's request and parse quotas across
  restarts on the same private volume (#103).

- Recover interrupted native Sheets handoffs by their verified file ID without
  issuing a duplicate import (#108).

- Enforce the hosted download interval across callers, redirects and HTTP retries (#103).

- Make the hosted request cancellation test trigger its deadline after the
  upstream call starts, avoiding timing-dependent CI failures.

## [0.5.0] - 2026-12-06

### Added

- Anonymous Streamable HTTP preview for public TÜİK search, resource details,
  and bounded CSV reads, with a Render deployment Blueprint (#154, #157).

- Offline release-slice file acceptance (#100): `docs/verification/issue-100/artifacts.py`
  builds a recorded-fixture briefing in Turkish and English with every report
  renderer and checks each saved file with an independent reader. The
  installed-package check gains a `reports` profile and verifies that a missing
  renderer extra fails only its own format; the package workflow runs it on
  Ubuntu, macOS and Windows.

- [GISCO NUTS 2024 boundary evaluation](docs/adr/0007-regional-data-and-boundaries.md#gisco-nuts-2024-evaluation-2026-12-07)
  for the province choropleth (#107). Level 3 geometry passes QA at 03M–60M,
  but the non-commercial, non-transferable terms and an inconsistent Türkiye
  lineage keep map bundling and export gated pending an owner decision.

## [0.4.0] - 2026-12-03

### Added

- `build_tuik_report` with `docx: true` and the optional `docx-out` extra adds
  an editable Word brief to the report bundle (#95). It has real heading
  styles, editable paragraphs and tables with repeating header rows, numbered
  captions, page headers and footers with page numbers, chart pictures beside
  editable chart data, and a source list linked only to official hosts.
  `docx_template` fills header and footer text from five fixed placeholders.
  The brief is drawn from the saved `report.json` and read back before it is
  returned.

- `build_tuik_report` with `pptx: true` and the optional `pptx-out` extra adds
  an editable 16:9 PowerPoint briefing to the report bundle (#93). It has
  native text, tables and line/bar charts with embedded data, a source, period
  and unit note on every analytical slide, and full citations in the speaker
  notes. The deck is drawn from the saved `report.json` and read back before
  it is returned.

- `build_tuik_report(pdf=true)` saves a searchable vector PDF with source links,
  report dates, tables and findings alongside the canonical evidence bundle.
  PDF authoring uses the optional `pdf-out` extra (#94).

- Saved reports include their reusable recipe. Refresh compares reviewed official
  snapshots and links a revision ledger without overwriting the earlier bundle (#99).

- `query_tuik_dimensions` adds an opt-in bounded DataBrowser pilot for six
  audited dataflows. It exposes versioned dimension codelists and confirmed
  coded selections with exact observation values and provenance (#105).

- `chart_tuik_data` adds a reusable ChartSpec, SVG and vector PDF artifacts, and
  horizontal/ranked bars, scatter and heatmaps. Enhanced charts include source
  notes, accessible themes and alt text while preserving legacy PNG calls (#90).

- `build_tuik_report` builds one validated, evidence-bound report (#91) for the
  PowerPoint, PDF and Word renderers. Evidence resolves to published
  observation IDs or deterministic calculation IDs. Findings get deterministic
  Turkish or English sentences or carry host narrative whose numbers must be
  bound by claims; changed values, signs, units, dates, periods, geographic
  scope, number locales and unsupported comparisons are rejected or kept as a
  marked draft. Latest release, latest observation, retrieval time and data
  cutoff stay distinct.
  Coverage gaps, adjustment differences and recipe notes become limitations.
  The bundle holds `report.json`, an escaped `report.md`, `evidence.csv` and the
  sources. Calculations now carry a deterministic `calculation_id`.

- `calculate_tuik_series` computes auditable derived values from reviewed
  observations (#89): absolute and percentage-point differences, percent
  change, previous-period and same-period-previous-year matching by calendar
  position, explicit trailing moving averages, min/max with every tie, and
  rebasing to a declared common period. Results list their formula, input
  observation IDs, output unit, half-to-even rounding and missing or undefined
  reasons. Incompatible units, measures, adjustments, frequencies and index
  bases are refused, and missing periods are never filled. `save=true` stores
  `calculation.json`, which `tuik_mcp.calculations.recompute` reproduces, with
  CSVs of inputs and results and the source file.
- Four guided MCP prompts and text-only recipes cover current releases,
  regional comparisons, trends and methodology audits. They make statistical
  selections explicit and give a sourced fallback when charting or the
  requested coverage is unavailable (#96).

- `get_tuik_observations` returns versioned observations from six reviewed CSV
  families and selected cells in three pinned XLS/XLSX releases. Values include
  CSV records or worksheet addresses with merged-header anchors, periods, units,
  geography and adjustment. The tool exposes period coverage and publication
  metadata, holds housing sales for review, and binds continuation to the
  snapshot, recipe version and selection (#87).
- `export_tuik_workbook` delivers a snapshot-pinned Excel workbook with original
  values, typed observations, materialized series summaries, source notes, and
  an editable line chart for a complete single-series selection (#92).
- [Hosted MCP pilot ADR](docs/adr/0006-hosted-mcp-pilot.md) records the
  authenticated transport decision, isolation and operating budgets, and a
  deterministic HTTP prototype using recorded TÜİK data (#102).
- Optional [local hosted MCP pilot](docs/HOSTED_MCP.md) with Streamable HTTP,
  OAuth introspection, isolated caller cursors and report files, and bounded
  single-worker admission (#103).
- `search_tuik(group_series=true)` folds the releases of a bulletin series (and
  their metadata) into the best-matching release, reporting `series.collapsed`,
  `series.releases` and `series.latest`; indexed bulletin/metadata results carry
  `series_id`, and `series=<id>` lists one series (#78). On 1,913 reviewed pairs,
  grouping raised series-collapsed nDCG@10 from 0.425 to 0.741 but lowered plain
  nDCG@10 from 0.856 to 0.553, so it is opt-in under the pre-registered plan.
  `evaluate_search.py collect-production` ranks a frozen corpus through the served
  backend, and `score-ai --documents` reports series metrics. Hybrid top tens are
  not identical across index builds; the report documents this.
- [Source-table audit](docs/verification/issue-86/README.md) of 60 public TÜİK
  files (#86). The default path traced 290 of 300 sampled observations.
  The ten remaining observations traced offline in two CSVs above the default
  download cap. The audit pins the sample and records workbook header, period
  and unit gaps for normalized reporting. A supplemental held-out 2021 ADNKS
  workbook traces seven population counts across six worksheets with an explicit
  offline cap. The default cell cap still rejects the full workbook.
- Report artifacts: `chart_tuik_data(save=true)` stores an immutable bundle with the
  PNG, the plotted values as CSV, notes and the unchanged source file. A versioned
  `manifest.json` pins each input's page, retrieval time, SHA-256 and selection, and
  each file's MIME type, size and SHA-256. Files are MCP resource links read with
  `resources/read`, or exported locally with `tuik-mcp-artifacts`. Storage is
  server-owned and budgeted (total/file bytes, files, lifetime, concurrent jobs),
  survives restarts and never follows caller paths or symlinks (#88).

- `tuik-mcp-doctor` reports local installation/settings errors, optional extras,
  prospective storage permissions and unverified model-cache state without
  changing configuration or provisioning a model. Network reachability probes
  require `--online`; their diagnostics redact URLs/credentials. Wheel/sdist
  installation CI checks core/viz profiles, packaged resources and nine-tool
  stdio discovery outside the checkout on Linux, macOS and Windows (#98).
- Archived midterm report PDFs, editable LaTeX sources, original template
  distribution notices and recorded verification under `output/pdf/`, with an
  artifact index in `output/README.md`. The submitted PDF is the V2 revision.
- Post-midterm competitive research and the evidence-backed institutional-output
  roadmap (#84), with retained issue plans and GitHub dependency verification.
  Downloaded third-party source snapshots and temporary render/build files remain
  local working artifacts.
- [Regional coverage audit](docs/adr/0007-regional-data-and-boundaries.md) verifies
  the 81-province TÜİK crosswalk, audited annual indicators and boundary eligibility
  for a future choropleth (#106).
- Optional hybrid lexical + semantic search (#21, ADR 0005).
  `tuik-mcp-index --embeddings` stores multilingual-e5-small vectors (`semantic`
  extra, ONNX). `search_tuik` fuses the lexical query with filtered k-NN by
  equal-weight RRF and reports `ranking`. On 1,689 reviewed pairs, nDCG@10 rose
  from 0.694 to 0.852 and MRR@10 from 0.880 to 0.990.
  - Abbreviation queries regress, and series-collapsed nDCG is unchanged.
  - Dataset-only, file-content and deep-page searches stay lexical.
  - The new grades come from a second, non-independent AI assessor.
- `collect-index --variants` collects the hybrid evaluation systems.
- [Sector benchmark protocol](docs/verification/issue-85/README.md) freezes
  24 tasks with official rubrics and records the current MCP tool and artifact
  baseline (#85).
- `scripts/mcp_benchmark.py` runs the same prompts through Claude Code with the
  TÜİK MCP, with web tools only and with no tools, and summarizes tool calls, costs
  and which answer numbers occur in tool output. The
  [2026-11-08 run](docs/verification/mcp-benchmark-2026-11-08.md) scored 10 / 8 / 2
  of 10 on hard TÜİK questions (single runs, AI-graded).
- `scripts/usage_perf.py` runs 32 usage checks over real MCP stdio and records
  latency, response size and upstream requests per call. The
  [2026-11-10 report](docs/verification/usage-performance-2026-11-10.md) has the
  before and after numbers for the changes below.
- [Dimensional data access audit](docs/adr/0008-dimensional-data-access.md) verifies
  six bounded DataBrowser selections, compares exact export values and records
  the key-free pilot decision (#104).

- Add an opt-in MCP App for the audited monthly national unemployment series,
  with adjustable filters, an accessible plot table and bundle-backed CSV (#101).
- Add a local comparison for audited 2024 and 2025 province population counts,
  with a separate national reference, İBBS crosswalk and artifact bundle (#107).

### Changed

- Document the office handoff pilot, including a reproducible Google Sheets
  import and in-place update and the Google Slides chart conversion loss (#108).
- Preserve occupied cells in the Sheets handoff, including blank-looking
  formulas, and skip the remote write when the marker already matches (#108).

- Dataset-filtered searches (`search_tuik(kind="dataset")`, `search_tuik_datasets`)
  use hybrid ranking when the index has vectors (#80, ADR 0005 decision 10). On a
  pre-registered, source-reviewed evaluation (1,887 pairs, one index build) the
  served equal-weight hybrid with abbreviation routing raised dataset nDCG@10 from
  0.655 to 0.690 and MRR@10 from 0.788 to 0.872; synonym, ASCII and typo queries
  regress slightly. `evaluate_search.py collect-datasets` reproduces the rankings.

- Retain existing PR review approvals after new commits on `develop` and `master`.
  The required approval count, CI checks and conversation-resolution requirement
  remain unchanged; the checked-in ruleset payloads match this policy.
- Index mapping schema 3 adds the optional `embedding` vector field; rebuild older
  indices once with `tuik-mcp-index --full`.
- `get_tuik_data` pages read without `query` now share the 64 KiB output budget
  (`TUIK_QUERY_MAX_OUTPUT_BYTES`). A page that would exceed it returns the rows that
  fit, with `truncated: true` and a warning naming `query={}`. A default read of a
  37-column workbook was 222 KB before.
- Tool results are compact JSON instead of indented JSON (20–35 % fewer bytes for
  row responses); `structuredContent` is unchanged and output budgets measure the
  compact form. Tools no longer declare a generic output schema.
- Hybrid search fetches highlights in a second, lexical request: warm searches take
  about 33 ms instead of 180–300 ms. Rankings, totals and facets are unchanged;
  multi-word synonyms are now highlighted as phrases, as in lexical mode.
- Chart images are 256-colour palette PNGs, about a third of the previous size.
- `inspect_tuik_data` reads the same parsed CSV snapshot as queries and charts: one
  parse and one cached copy per file instead of two.
- The User-Agent carries the installed package's major.minor version.

### Fixed

- Stop abandoned hosted HTTP calls and retain parse admission until in-flight
  worker threads finish. Add a four-caller capacity replay (#103).
- Pause hosted fetches to a failing TÜİK host with a paced recovery probe
  and retain normal cache expiry during outages (#103).

- Weekly live contracts accept bulletin dataflow links without the optional
  databrowser `categories/` path, which TÜİK stopped sending in November 2026.
  They check classification through the export catalog instead. The live MCP
  workflow also expects `chart_tuik_data` in the tool list (#37).
- Fail the weekly MCP smoke on tool inventory drift and record the mismatch
  in its JSON report (#37).
- Bare curated abbreviations (TÜFE, ÜFE, Yİ-ÜFE, GSYH, HİA, ADNKS, NACE) use
  synonym-aware lexical ranking, with stable score/ID ordering and an explicit
  reason, without loading the embedding model (#79). Replaying the unchanged
  #21 pool restores abbreviation nDCG@10 from 0.8331 to 0.9110 and raises overall
  nDCG@10 from 0.8516 to 0.8613; TÜFE individually regresses. The other 42 queries
  retain their hybrid rankings. Existing AI grades are reused, with no new live
  retrieval or independent human validation.
- A bulletin number that does not exist returns `not_found` instead of
  `malformed_response`.
- A `search_tuik` theme filter that matches nothing adds a warning that themes match
  a full `list_tuik_themes` name exactly.
- Hybrid `search_tuik` no longer returns semantic neighbours for a query with no
  lexical match. Gibberish such as `xqzvkj` returned 50 unrelated datasets; it now
  returns no results and a warning. English-only queries such as
  `unemployment rate` are affected in the same way. None of the 48 evaluation
  queries changes (ADR 0005, decision 8).

## [0.3.0] - 2026-11-05

### Added

- Versioned release candidate, installation/upgrade notes and final acceptance
  evidence for the indexed-search milestone. Reviewed promotion, annotated tag
  and GitHub release publication remain explicit release steps (#29, #24).
- Full-metadata relevance comparison on 3,424 frozen documents and 1,390 pooled
  AI-reviewed pairs, with all five systems' overall/category/type metrics,
  retained source evidence and 55 documented revisions. The existing synonym
  default has the best matched-corpus nDCG@10/pooled recall; built-in Turkish has
  better MRR. A real full-index MCP smoke and live contracts passed. Independent
  human validation and v0.3.0 publication are not implied (#20; acceptance evidence for #29).
- `chart_tuik_data` draws CSV/XLS/XLSX rows as a PNG line or bar chart (MCP image
  content) with a JSON summary of each series' points, gaps and first/last/min/max.
  It shares `get_tuik_data`'s snapshot, filters and query. It adds label columns,
  `series` splitting for long-format dataflows, `last` and line `labels`, and shows
  the title, unit, source and retrieval date. Gaps are never drawn as zero.
  matplotlib is the optional `viz` extra (#72).
- Source-checked sequential AI relevance review with live stdio MCP query/resource
  replay, bounded table probes, retained first-pass grades and explicit revision
  reasons. `score-ai --require-reviewed` validates full-pool coverage and source
  references. ADR 0004 adopts the disclosed AI method for project acceptance;
  independent human validation is not implied (#11, #20).
- Explicit single-AI relevance pilot over 917 pooled query–document pairs, with
  a source-bound `score-ai` path that cannot satisfy the human release gate.
  Blank CSV judge sheets support spreadsheet editing and validated import;
  `score --require-complete` rejects pending human judgments/adjudication (#11, #20).
- Indexed MCP release smoke (`--indexed-only`, optional `--index-query`) follows
  a real OpenSearch dataset hit through resource resolution to verified bounded
  CSV rows, rejecting fallbacks. Full smoke selects portal search explicitly for
  tables/publications; v0.3.0 readiness documents remaining evaluation/release gates (#29).
- Frozen-corpus OpenSearch evaluation collection for built-in Turkish, multi-field
  and synonym variants, with engine/configuration provenance, deterministic ties,
  disposable indices and rejection of incomplete runs. Relevance judgments and
  the final full-corpus comparison is recorded above (#20).

- `search_tuik` uses the optional metadata index for datasets, bulletins and metadata
  with kind/theme/date/downloadability filters, scores, highlights, provenance,
  bounded full-match kind/theme facets and explicit source/backend reporting.
  Existing `results` and `query`/`limit` calls remain supported; `live=true` selects
  the portal. Literal/portal fallbacks report unsupported filters and unavailable
  facets, with null totals/truncation when unknown (#18).
- `read_tuik_document(..., tables=true)` returns a PDF page's ruled tables, best
  effort, with page, title, header or positional columns, string rows and
  warnings. Zebra-striped fragments are joined and unruled rows rebuilt. Coverage
  was measured on the recorded publication and methodology PDFs (#8).
- File content index: `tuik-mcp-index --content` indexes the workbook tables
  (titles, headers, notes) and PDF passages of the newest bulletin per series, and
  `--content-file` adds files on demand. `search_tuik` with `kind="table"` or
  `kind="document_chunk"` returns the file ID with the matching `sheet` or `page`.
  Downloads are budgeted per run and cached in a content state (#22).
- Separate OpenSearch 3.3.2 integration CI job with service health checks and retained
  JUnit results. Opt-in real-cluster tests cover Turkish case/ASCII/inflection,
  apostrophes, abbreviation synonyms, typos, combined filters, highlights and both
  fallback routes, using UUID-isolated indices and recorded upstream fixtures (#19).

### Changed

- Index schema version 2 adds `page`/`sheet` locators; run one `--full` build after
  upgrading (#22).

### Fixed

- Metadata crawling deduplicates advertised formats before enforcing the unique
  format budget, so bulletins with many XLS attachments remain indexable. Recorded
  bulletin retrieval times can be preserved when replaying retained responses (#20).
- Historical bulletin-series links may omit their display title; the crawler
  retains their validated URL identity instead of rejecting the whole bulletin (#20).
- Optional bounded listing retries recover overlapping portal pages only when
  every pass retains the advertised total and dates and the union reaches the
  exact unique-ID count. Unresolved or changing corpora still fail before detail
  downloads, indexing or checkpointing (#20).
- Relevance baseline collection explicitly disables the optional index, supports
  the same frozen metadata JSONL as the OpenSearch variants and rejects resume
  against a changed corpus. Atomic, optionally compressed checkpoints retain
  reproducible full-corpus evidence (#20).
- Search evaluation rejects orphaned or malformed document metadata before
  scoring or judge-sheet export. Resumable baseline collection records provenance
  in every checkpoint and rejects changed/missing source revisions or collector
  hashes before network access or checkpoint writes (#11).

## [0.2.0] - 2026-10-29

### Added

- Optional `get_tuik_data` structured queries: bounded projection, exact equality and
  membership, inclusive numeric/date/period ranges, stable multi-key sorting and
  authenticated process-local cursor pagination. Complete result snapshots preserve
  source strings/provenance; expired, evicted or mismatched cursors require restart
  without silently downloading a newer file. `TUIK_QUERY_*` budgets bound scans,
  sorting, retained state and UTF-8 responses; legacy calls remain compatible (#52).

- Release acceptance smoke paths explicitly follow a bulletin's related CSV dataset
  and a bulletin Excel attachment, recording snapshot/source provenance, package and
  Python versions, and pacing. The eight-tool verification and release checklist
  distinguish prepared code from the final promotion/tag (#10).

- `SearchBackend` protocol with `OpenSearchBackend` (synonym-aware `best_fields` over
  title, ASCII title, description, body and theme; a weaker first-letter-preserving
  fuzzy clause; kind/theme/downloadable/publication-date filters; bounded highlights),
  `LiteralBackend` (previous dataflow matching) and `PortalBackend`. With
  `TUIK_OPENSEARCH_URL` set, `search_tuik_datasets` ranks the index and reports
  `backend`; an unconfigured or unreachable cluster falls back to literal (datasets)
  or portal (general) search with a warning (#17).

- `inspect_tuik_data` profiles a CSV/XLS/XLSX table before querying: exact column keys,
  most frequent observed values with counts, empty counts, uninterpreted placeholder
  symbols and conservative inferred type hints that never resolve ambiguous separators
  or dates. Coverage, distinct-count exactness and output budgets are explicit and
  configurable (`TUIK_INSPECT_*`); profiles are cached per file snapshot (#51).

- `tuik-mcp-index` crawls public metadata and writes it to OpenSearch: `--full`
  loads a new versioned index, verifies its document count and atomically moves the
  alias, keeping previous versions for rollback; `--incremental` upserts only new or
  changed documents and reports stale IDs without deleting them. Crawl state advances
  only after a successful write; `--dry-run` plans without writing (#16).

- GitHub branch ruleset payloads requiring PRs, one approval and CI for `master`
  and `develop`, with a tested branch-policy check enforcing topic PRs into
  `develop` and promotions only from `develop` into `master`.

- Turkish search evaluation preparation: 48 categorized queries, real portal/literal
  baseline snapshots, pooled top-ten candidates, independent judge sheets, validated
  label merge and corpus-aware nDCG/MRR/pooled-recall/Cohen's κ reporting. Human
  judgments and measured baseline quality remain pending (#11).

- `read_tuik_document` reads PDF publication, report and methodology pages with
  glyph deduplication, Turkish text normalization, page provenance and bounded
  character output. Same-page `next_offset` continuation prevents skipped text;
  blank/scanned pages are explicit and OCR stays out of scope (#7).
- Shared parsed PDF page caching and configurable PDF page/glyph budgets complete
  the file-reading cache/limit paths. Repeated cancellation retains the worker slot (#9).

- `get_tuik_data` reads verified XLS/XLSX files into bounded rows with sheet selection,
  exact filters, units, titles, source notes, layout warnings and file provenance.
  Bulletin dataflow CSV choices still take precedence; file IDs select Excel explicitly (#6).

- Configurable spreadsheet input budgets, XLSX archive/grid preflight and a byte-bounded
  one-hour file/parsed-table cache. Worker cancellation retains the parsing slot until
  the worker finishes; parser budget failures report `parse_limit_exceeded` (#9).

- Stable, title-derived IDs for downloadable tables (`table:`), reports
  (`report:`), publications (`publication:`) and bulletin files
  (`press:<id>:file:<key>`, in `download_links[].resource_id`). They resolve in a
  fresh server session by re-reading the bulletin or searching for the title;
  download URLs change over time (ADR 0003, #27).
- XLS/XLSX table parser for TÜİK spreadsheets: title, English title and unit
  rows, multi-row bilingual headers, section rows, forward-filled row labels,
  number-format precision, footnotes and source lines; raw-grid fallback with a
  warning for unrecognized layouts. `xlrd` and `openpyxl` become runtime
  dependencies (#5).
- Automatically close explicitly completed issues when their PR is merged into
  `develop`, with offline tests and documented PR-body closing directives.
- Weekly, optional live contract checks with JSON/JUnit/log artifacts, deduplicated
  failure issue reporting, a no-traffic reporting exercise and a triage guide (#28).
- Bulletin metadata exposes related dataflows with catalog export formats and
  category paths. `get_tuik_data` returns `related_datasets` choices for these
  bulletins; callers select a reusable `flow:` ID to retrieve CSV rows (#26).
- Optional local OpenSearch 3.3.2 Compose stack, Dashboards profile, search client
  extra and validated environment settings (#12). Existing tools stay live-only.
- A 12-file, 2.64 MB official XLS/XLSX/PDF fixture corpus with provenance, SHA-256,
  reviewed golden source observations and a paced refresh script (#4).
- Shared parser models and registry, with CSV parsing offloaded from the MCP event
  loop and parsing library decisions recorded in ADR 0001 (#3).

- Git Flow process: `develop` branch, CI workflow, PR and issue templates,
  `CONTRIBUTING.md` and this changelog.

- Packaged Turkish/ASCII analysis settings and candidate search-time synonym graphs,
  a reproducible OpenSearch token/retrieval probe, measured ASCII-inflection limits,
  search field design and the optional derived-index architecture ADR (#13).

- Validated metadata-only `IndexDocument` schema, packaged strict OpenSearch mapping,
  isolated title-prefix field, versioned physical index names and opt-in real-cluster
  mapping verification (#14).

- JSON-only metadata crawler with full listing enumeration, source-aware category and
  series relations, replayable incremental snapshots, atomic JSONL/state output,
  explicit partial dry runs and crawl-specific pacing/429 cooldown (#15).

### Changed

- `get_tuik_data` CSV exports now use the one-hour content-addressed file snapshot
  shared with Excel/PDF and `inspect_tuik_data` (previously only CSVs up to 256 KiB
  were cached for 10 minutes). `ok` responses report `snapshot_id`, and CSV
  `retrieved_at` is the snapshot's retrieval time (#51).

- Weekly live contract checks run the full MCP smoke workflow once, preserving
  the separate JSON report without duplicating upstream requests (#28).

- README client configuration uses a generic path instead of a developer's machine path.

### Fixed

- Numeric range operands follow the same ambiguity rules as source values:
  integer-only columns cannot silently interpret `1.234`/`1,234` as decimal bounds.
  Invalid operands identify the range minimum/maximum and expected notation (#52).

- Live MCP smoke forwards `TUIK_*` settings to its stdio server so configured request
  and download intervals are honored, including slower release verification (#10).

- Complete metadata crawls reject overlapping pages when unique bulletin IDs do
  not match the upstream total, preserving prior output/state instead of silently
  losing unseen bulletins. Reports retain incomplete-listing diagnostics (#15).

- XLSX preflight counts optional cell coordinates within each row instead of
  accumulating columns across the worksheet, preserving correct cell-budget checks (#9).

- Parser errors are translated at one service boundary into source error codes
  (`parse_failed`, `invalid_filters`, `unsupported_download`; CSV keeps
  `malformed_response`), so file problems are never reported as `invalid_input` (#39).
- Bulletin dataflows retain category paths at every depth. Catalog outages preserve
  bulletin metadata without caching unconfirmed availability, and unavailable
  related datasets no longer prevent existing file downloads (#26).
- Empty or whitespace-only `TUIK_OPENSEARCH_URL` values disable the optional backend
  instead of preventing the MCP server from starting (#12).
- Production download verification recognizes XLSX archives served with XLS media
  types; interrupted fixture refreshes retain unprocessed resume entries (#4).
- Parser failures are distinct from invalid caller input; the CSV adapter keeps
  its existing source-error codes (#3).

- TÜİK's download throttle page is no longer reported as `unsupported_download`.
  Table/document downloads run one at a time at least 6 seconds apart
  (`TUIK_DOWNLOAD_INTERVAL_SECONDS`), the page's countdown is honored with a retry,
  and persistent throttling returns `download_throttled` (#2).

## [0.1.0] - 2026-10-17

### Added

- MCP stdio server with `search_tuik`, `get_tuik_resource`, `get_tuik_data`,
  `list_tuik_themes` and `search_tuik_classifications`.
- `search_tuik_datasets` for the public export catalog, with theme and
  downloadable-only filters and reusable `flow:` IDs.
- Bounded, rate-limited HTTP client with host allowlist and in-memory TTL cache.
- Offline test suite, opt-in live tests and `scripts/live_smoke.py`.
- Dockerfile.

[Unreleased]: https://github.com/ByRock010/TUIK-Data-MCP-Server/compare/v0.5.0...develop
[0.5.0]: https://github.com/ByRock010/TUIK-Data-MCP-Server/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/ByRock010/TUIK-Data-MCP-Server/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/ByRock010/TUIK-Data-MCP-Server/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/ByRock010/TUIK-Data-MCP-Server/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/ByRock010/TUIK-Data-MCP-Server/releases/tag/v0.1.0
