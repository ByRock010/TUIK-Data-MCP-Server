# tuik-mcp

A locally runnable Python MCP server for publicly accessible Türkiye İstatistik
Kurumu (TÜİK) statistical resources. It searches the current data portal, retrieves
bulletin and dataset metadata, returns bounded rows from public CSV and Excel exports, and
verifies official table downloads. Runtime results always come from TÜİK.

Version 0.5.0 adds a public Streamable HTTP preview. It now serves the same
fifteen tools as the local server, for discovery, table and document reading,
charts, analysis and reports, under shared daily limits. Set up a remote connector
with the [public MCP guide](docs/PUBLIC_MCP.md). See the
[release notes](docs/releases/v0.5.0.md) and [release checklist](docs/RELEASE_0.5.0.md).

## Implemented tools

| Tool | Purpose |
| --- | --- |
| `search_tuik(query, limit=10, kind=None, theme=None, published_after=None, published_before=None, downloadable_only=False, live=False, group_series=False, series=None)` | Turkish indexed discovery with filters, highlights and facets; table/PDF-page content search; optional live portal search |
| `search_tuik_datasets(query, limit=10, downloadable_only=True, theme=None)` | Search the export catalog for datasets with reusable IDs and public export formats |
| `get_tuik_resource(resource_id)` | Metadata, official source and available downloads |
| `get_tuik_data(resource_id, filters={}, limit=100, sheet=None, query=None, cursor=None)` | CSV/XLS/XLSX rows; optional projection, typed predicates, stable sorting and snapshot-bound continuation |
| `inspect_tuik_data(resource_id, sheet=None, columns=None, max_values=20)` | Profile a CSV/XLS/XLSX table: exact column keys, observed values, empty counts and type hints |
| `chart_tuik_data(resource_id, x, y, chart="line", series=None, sheet=None, filters=None, query=None, last=None, title=None, decimal_separator=None, labels=None, save=False, chart_options=None)` | Plot CSV/XLS/XLSX rows with a JSON summary and optional downloadable PNG, SVG, PDF and reusable chart data (needs the `viz` extra) |
| `get_tuik_observations(resource_id=None, filters=None, period_from=None, period_to=None, limit=50, snapshot_id=None, cursor=None)` | Typed observations of reviewed source families: exact values, CSV record lineage, period, geography, unit, measure and adjustment; without `resource_id`, lists the recipes |
| `calculate_tuik_series(resource_id, operation, filters=None, basis=None, periods=None, window=None, base_period=None, period_from=None, period_to=None, decimals=2, snapshot_id=None, save=False)` | Derived values from reviewed observations: differences, percent and percentage-point changes, moving averages, extrema and rebasing, with formula, input IDs, unit and rounding; `save` stores a recomputable bundle |
| `build_tuik_report(spec)` | Evidence-bound report for every renderer: resolves observation, calculation and series evidence, checks every number, date and comparison in the narrative against it, and saves `report.json`, an escaped `report.md`, `evidence.csv` and the sources |
| `refresh_tuik_report(manifest_uri, series_through=None, source_cutoff=None)` | Replay a saved report against current official evidence and retrieve the change ledger and preserved baseline |
| `export_tuik_workbook(resource_id, filters=None, period_from=None, period_to=None, snapshot_id=None)` | Export a reviewed observation selection as an editable XLSX with analysis, original values and a provenance manifest |
| `read_tuik_document(resource_id, page=1, max_chars=8000, offset=0, tables=False)` | Read a PDF page with bounded text and continuation; optional best-effort page tables |
| `list_tuik_themes()` | Current major statistical categories |
| `search_tuik_classifications(query, limit=10)` | Classification Server search, including NACE |
| `query_tuik_sdmx(dataflow=None, version=None, search=None, dimension=None, filters=None, start_period=None, end_period=None, last_n=None, offset=0, limit=100)` | Optional, needs `TUIK_API_KEY`: search every dataflow of TÜİK's official SDMX service, read its dimensions and codes, and fetch only the selected series and periods |

Every response includes `source_url`, `retrieved_at` (UTC) and `publisher`.
Collections also include provenance for individual records. Missing fields are
null or empty arrays. Source text is untrusted content, never executable code or
instructions.

## Installation

The [local hosted pilot](docs/HOSTED_MCP.md) provides an optional authenticated
Streamable HTTP entry point and a loopback TLS recipe.


For installation from a built wheel, Windows instructions, client setup and the
read-only `tuik-mcp-doctor` command, see [installation and diagnostics](docs/INSTALLATION.md).
The examples below install from a source checkout; no public package-index
publication or ownership of the distribution name is implied.

Requires Python 3.12 or newer. From the directory containing `pyproject.toml`:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev,viz]'
```

The `viz` extra installs matplotlib for `chart_tuik_data`. Without it, every
other tool works and the chart tool returns `visualization_unavailable`.
The optional `semantic` extra (`fastembed`, ONNX, no PyTorch) enables
[hybrid semantic search](#hybrid-semantic-search) on an index built with
`--embeddings`.

Alternatively, with uv:

```bash
uv venv .venv
uv pip install --python .venv/bin/python -e '.[dev,viz]'
```

The implementation uses FastMCP from the **official MCP Python SDK 1.x**
(`mcp.server.fastmcp`), not the separate `fastmcp` distribution. The dependency
constraint deliberately excludes the incompatible SDK 2.x API.

## Run

```bash
.venv/bin/tuik-mcp
# Equivalent:
.venv/bin/python -m tuik_mcp.server
```

The server speaks MCP over stdio. Waiting silently for protocol input is normal.
Connect with an MCP client rather than typing conversational text into stdin.
Logging goes to stderr; stdout is reserved for MCP messages.

## Connect an MCP client

A Claude Desktop style configuration is:

```json
{
  "mcpServers": {
    "tuik": {
      "command": "/absolute/path/to/TUIK-Data-MCP-Server/.venv/bin/tuik-mcp",
      "args": []
    }
  }
}
```

Replace `command` with the absolute path to your environment's `tuik-mcp`
executable (`Scripts/tuik-mcp.exe` on Windows). Any stdio-compatible MCP
client can launch the same command; no API key or working-directory setting is
required. Restart the client after changing its configuration.

## Guided workflows

Clients that expose MCP prompts can list and open these four recipes. In a
client without a prompt menu, paste the example question and follow the same
tool sequence. The examples correspond to the
[frozen benchmark tasks](docs/verification/issue-85/tasks.json).

| MCP prompt | Text-only example and first steps |
| --- | --- |
| `latest_indicator_brief` | “Son TÜFE bültenindeki yıllık ve aylık değişimi, dönemi ve baz yılını ver.” Start with live bulletin search, then open the returned ID. |
| `regional_comparison` | “2025 ADNKS sonuçlarına göre İstanbul ve Ankara il nüfuslarını karşılaştır.” Open the regional release, inspect the table, and select the exact province labels. |
| `trend_analysis` | “Altın hariç dış ticaret hadlerinde gıda grubunun 2015 Ocak–Mart eğilimini göster.” Discover the dataset, inspect its exact columns or reviewed recipe, and retrieve the full selected range. |
| `source_methodology_audit` | “Eylül 2026 işgücü araştırmasının görüşme yöntemlerini ve örnek hacmini sayfa numarasıyla doğrula.” Follow the release's methodology link and read the relevant document pages. |

Before asking for a report or artifact, verify the indicator, observation
period and frequency, geography, unit/base, adjustment, release cutoff and
output format. An unsupported request such as monthly unemployment for
İstanbul should identify the missing geography/frequency combination and offer
annual provincial or monthly national estimates, labelled by scope.

If indexed search is unavailable, use the Turkish literal dataset catalog or
live portal search. The trend workflow can provide a PNG and its CSV/source
bundle when the visualization extra and client support are present. A sourced
text table uses the same selection in a core-only installation or text client.

## Example questions and calls

```text
TÜİK'te enflasyonla ilgili veri kaynaklarını bul.
Türkiye nüfusu ile ilgili TÜİK tablolarını göster.
İşsizlik konusunda en güncel TÜİK kaynaklarını bul.
NACE sınıflamasını TÜİK'te ara.
```

```json
{"query": "işsizlik", "limit": 10}
{"resource_id": "press:57987"}
{"resource_id": "flow:DF_ALTINSIZ_DTH+V1.0", "filters": {}, "limit": 5}
```

`search_tuik` uses the metadata index when configured. It covers dataflows,
bulletins and bulletin metadata; set `live: true` to search the current portal,
including tables and publications outside the index. No additional tool is needed.
Existing `query`/`limit` calls and the `results` collection remain supported.

```json
{"query": "issizlik", "kind": "bulletin", "theme": "İstihdam, İşsizlik ve Ücret", "published_after": "2026-01-01", "limit": 5}
{"query": "TÜFE", "downloadable_only": true, "limit": 5}
{"query": "metodoloji", "live": true, "limit": 5}
```

`kind` accepts `dataset`, `bulletin` or `metadata`, or `table` / `document_chunk` to
search inside indexed files (#22): workbook table titles, headers and notes, or PDF
passages. Such a result's `id` is the file, with `sheet` or `page` locating the
match for `get_tuik_data` or `read_tuik_document`; without a kind, file content is
never returned. See [file content index](docs/CONTENT_INDEX.md).

```json
{"query": "CATI telefonla görüşme", "kind": "document_chunk", "limit": 3}
```

Monthly bulletins can fill a page with releases of one series. Set
`group_series: true` for one result per bulletin series (#78): its best-matching
release, with `series.collapsed` (other matching releases or metadata folded in),
`series.releases` and `series.latest` (the newest indexed release). Indexed
bulletin and metadata results always carry `series_id`; pass it as `series` to
list that series' releases. `total` and facets still count documents.

```json
{"query": "Sanayi Üretim Endeksi", "group_series": true, "limit": 10}
{"query": "Sanayi Üretim Endeksi", "series": "series:press:45729", "limit": 20}
```

Grouping is off by default. On the reviewed 48-query pool it raised
series-collapsed nDCG@10 from 0.425 to 0.741 but lowered plain nDCG@10 from 0.856
to 0.553, because the rubric counts every historical release as relevant; see the
[evaluation](docs/verification/issue-78-series-grouping-2026-11-19.md).

`theme` is an exact full stored
name (case-sensitive for this tool; use `list_tuik_themes`). Publication bounds are
inclusive ISO dates (`YYYY-MM-DD`, UTC); dataflows without a publication date do
not match a date range. `downloadable_only` means advertised availability, which
is verified only when fetching data.

Each indexed result adds `score`, `highlights`, `indexed_at`, all `themes`,
`downloadable` and `formats`; existing `id`, `resource_type`, `theme` (first theme),
`source_url` and provenance remain available. IDs resolve through
`get_tuik_resource` in a fresh session while the upstream resource exists.
`source` (`index`, `portal`, `catalog`) and `backend` (`opensearch`, `portal`,
`literal`) identify what actually answered. `total` counts matches before `limit`;
`truncated` says whether some were omitted. Both may be null when a kind-filtered
portal sample cannot establish the full total.

`facets.kind` and `facets.theme` count the entire filtered match set, before the
result limit. Each has `counts`, `truncated` and `count_error_upper_bound`; at most
3 kinds and 50 themes are returned. Top-level `indexed_at` is the latest document
indexing time among all matches (null for no matches). Hits keep their own indexing
times, so incremental updates do not imply a single snapshot timestamp.
Highlights contain untrusted source text, including `<em>` markers.

Without a configured/reachable index, dataset-only requests use literal catalog
matching; other requests use the portal. Warnings name the fallback and any
unsupported filters: the portal can apply only `kind`, within its first 50 results.
`live: true` always selects the portal, including for dataset queries. Facets,
scores, highlights and indexing times are unavailable on these paths; no page-only
facet counts are presented as corpus totals. See [search backends](docs/SEARCH_BACKEND.md)
for limitations and [search evaluation](docs/SEARCH_EVALUATION.md) for the
disclosed AI source-reviewed comparison and optional independent human study.

To find datasets that can return rows, first call `search_tuik_datasets`:

```json
{"query": "işsizlik", "limit": 5}
{"query": "nüfus", "theme": "Nüfus ve Demografi", "limit": 5}
```

Then pass a returned `flow:` ID to `get_tuik_resource` or `get_tuik_data`. The dataset
search returns `available_formats`, advertised `download_links`, `updated_at` when
provided, the major theme, and source provenance. It searches a cached copy of the
official export catalog, using Turkish case-insensitive matching: every query word
must appear in the title, description or major theme. Exact titles rank first,
followed by title phrase/word matches; ties use title and ID. This is literal text
matching, without stemming or semantic search. Optional `theme` must match the full
major theme name, case-insensitively; use `list_tuik_themes` to discover names.
When an OpenSearch index is configured (see below), the same tool ranks the index
instead (`backend: "opensearch"`) with Turkish stemming, ASCII folding and
abbreviation synonyms, plus semantic ranking when the index has vectors
(`ranking: "hybrid"`, #80); results still resolve through the live catalog, and any
fallback to literal matching is reported in `warnings`.

By default only datasets advertising public exports are included. Set
`downloadable_only: false` to also discover entries without an export.
`total` counts all matching catalog entries before the result limit; `truncated`
indicates omitted matches. Discovery does not download export files. Availability
is checked by `get_tuik_data`, so advertised links remain `verified: false` until
fetched. Catalog-backed IDs work across sessions while the upstream record exists.

Bulletin metadata also includes `related_datasets`, parsed from the official
`tables` and `statisticalTables` dataflow links. Each entry carries a reusable
`flow:` ID, title, source URL, category path (when present), advertised formats and
`downloadable`. Availability is matched against the same cached export catalog
used by dataset search. Missing or non-exportable entries remain visible with
`downloadable: false`; links are not verified until downloaded. A catalog failure
keeps the bulletin metadata and file links available, with a note that related
availability is unconfirmed. This degraded metadata is not cached, so the next
request retries the catalog.

For example, inspect `press:58347` and call `get_tuik_data` with a returned
`flow:` ID to retrieve that table's CSV. `get_tuik_data(press:...)` returns
`status: related_datasets` when at least one related table is downloadable;
filters on the bulletin
return `unsupported_filters` with the same choices. Apply filters to the chosen
`flow:` ID after inspecting its exact column names. Without CSV choices, the first linked file is read when it is Excel; use an
explicit file ID to choose a particular table. If no related dataset is downloadable, existing
file downloads remain usable; with no files the response is `not_structured`.

The third example is a public foreign-trade CSV verified during development.
For other resources, use the ID returned by search. These IDs are reusable across
server restarts:

| ID | Resource | Resolved by |
| --- | --- | --- |
| `press:58298` / `press:58298:metadata` | Bulletin / its metadata page | Bulletin detail |
| `press:58298:file:<slug>~<digest>` | One file of a bulletin (`download_links[].resource_id`) | Bulletin's current file list |
| `table:`, `report:`, `publication:<slug>~<digest>` | Downloadable search result | Fresh portal search for the slug |
| `flow:DF_…+V1.0` | Dataset with public exports | Export catalog |

TÜİK's download URLs change over time, so these file IDs are derived from the exact
title instead: the slug keeps them readable and is the search text, the digest pins
the case-sensitive title, and `.2`, `.3`, … separate later files with the same title.
An ID therefore names "the current file with this title"; it follows TÜİK updates
and fails with `not_found` if TÜİK removes or renames the file. See
[ADR 0003](docs/adr/0003-resource-identities.md). Remaining `resource:` and
`classification:` IDs are bounded in-memory search handles: search again after a
restart, expiration (one hour), or cache eviction.

`get_tuik_data` returns one of:

- `ok`: CSV/Excel `columns`, string-valued `rows`, `total_rows` after filtering, and
  `truncated`. Turkish decimal text, labels and missing-value markers are retained.
- `related_datasets`: the bulletin links dataflow tables. Choose a returned `flow:`
  ID marked `downloadable: true` and call this tool again to retrieve CSV rows.
  No table is selected automatically; existing file downloads remain in the response.
- `download_available`: an actual file has been downloaded within the size bound
  and its signature/media type checked. `download_links` includes its official URL,
  format, verification flag and byte count. PDF and ZIP remain downloads in this tool; read PDF pages, and best-effort PDF tables, with `read_tuik_document`.
- `not_structured`: no supported public export is advertised.
- `unsupported_filters`: filters were requested for a resource without CSV/Excel rows; none applied.
- `error`: a structured `code`, `message`, and source URL, for example an upstream
  timeout, unavailable resource, oversized export or `download_throttled` (TÜİK kept
  limiting file downloads; the message says when to retry). MCP schema validation
  failures are standard MCP tool errors before execution.

CSV/Excel filters are **local exact string equality**, not a universal query language.
Call `inspect_tuik_data` (or `get_tuik_data` without filters) to learn the exact column
labels, then use those labels as keys. A limit bounds returned rows (1–1000), not the full upstream file download.
An unsupported filter column is an error. File download URLs can expire or change;
repeat the search/detail request if necessary.

For Excel, select `download_links[].resource_id` from bulletin metadata and call
`get_tuik_data` with that file ID. The first worksheet is the default; `sheets`
lists available names and optional `sheet` chooses one. Results include `format`,
`extraction`, `sheet`, `table_title`, `table_title_en`, `unit`, `table_notes`,
`source_note`, `layout` and `warnings`. Existing `notes` retains resource metadata.
Column labels remain as published (often bilingual); `columns_en` can be empty.
Unrecognized layouts return a raw grid with explicit warnings. Exact filters use
these returned column labels. File URL, sheet and retrieval time identify the
source snapshot for citation. Passing `sheet` for a CSV is an input error.
When a bulletin offers dataflow CSV choices, choose a `flow:` ID for CSV or an
explicit file ID for Excel; no related table is selected automatically.
`ok` responses include `snapshot_id`, the SHA-256 of the retained file snapshot.

## Inspect a table before querying

`inspect_tuik_data` selects the same file as `get_tuik_data` (CSV first; bulletins with
dataflows return `related_datasets` for an explicit choice; Excel defaults to the first
sheet) and profiles it instead of returning rows:

```json
{"resource_id": "flow:DF_ALTINSIZ_DTH+V1.0"}
{"resource_id": "<bulletin Excel file ID>", "sheet": "Tablo", "columns": ["Yıllar - Years [column 1]"], "max_values": 50}
```

Each entry in `columns` has the exact `name` accepted as a `get_tuik_data` filter key,
`label_en` when the workbook provides one, `non_empty` and `empty` counts, the most
frequent observed `values` with counts (use them verbatim as filter values),
`distinct_count`, and a conservative `type_hint` (`string`, `number`, `date`, `period`,
`mixed` or `unknown`) marked `type_hint_source: "inferred"`. CSV and Excel declare no
semantic types, so every hint comes from observed strings:

- Numbers report the observed `decimal_separator` (`.` or `,`); `1.234`-style values
  alone are `ambiguous` (thousands or decimal) and are never converted.
- Only valid ISO dates are `date`; `01.02.2024` stays a `string`. SDMX-style periods
  (`2024-01`, `2024-Q1`, `2024M02`) are `period`; bare years are `period` only when the
  header names a time dimension (Yıl, Year, Dönem, Zaman, Ay...), otherwise `number`.
- Zero-padded codes such as `01` are strings. Symbols such as `-`, `..` or `x` are
  counted under `placeholders` without being read as zero or missing; they stay in
  `values` because they are valid exact filter values.
- Values longer than 200 characters are shown shortened with `truncated: true` and
  cannot be used as filters.

Coverage is explicit. `rows_examined` of `total_rows` were profiled and `complete`
says whether that is the whole parsed table; counts and `distinct_exact` are exact
only for complete scans without capped distinct tracking. `values_complete` says
whether every distinct value is listed. Observed values describe this file, not an
official code list or statistical dimension. The response keeps `unit`,
`table_notes`, `source_note`, `layout` and warnings (including raw-layout warnings),
plus `source_url`, `retrieved_at`, `sheet` and `snapshot_id`. Unknown sheets are
`invalid_input`; unknown `columns` are `invalid_columns`; file problems keep their
source error codes.

Inspection and queries share the one-hour file snapshot: inspecting again or calling
`get_tuik_data` afterwards reuses the downloaded file, and the same `snapshot_id`
confirms both read the same version. Budgets (`TUIK_INSPECT_*` in `.env.example`)
bound rows scanned (100,000), columns profiled (100; pass `columns` for others),
distinct values tracked per column (10,000) and column-profile output (64 KiB,
measured as UTF-8 bytes of the compact JSON the MCP response carries). When output
is limited, listed values shrink first, then trailing columns are omitted, with
warnings; a single profile that cannot fit is omitted rather than exceeding the
limit. `max_values` (1–200) and `columns` (1–50 names) are validated.

## Query and paginate a table

After `inspect_tuik_data`, pass `query={}` to page through a complete table, or
provide a projection, predicates and ordered sort keys. Existing calls without
`query`/`cursor` keep their first-rows/exact-filter behavior.

```json
{
  "resource_id": "flow:DF_ALTINSIZ_DTH+V1.0",
  "limit": 10,
  "query": {
    "columns": ["Zaman (2015-01)", "Gözlem Değeri"],
    "predicates": [
      {"op": "eq", "column": "Gözlem Sıklığı (M)", "value": "Aylık"},
      {"op": "range", "column": "Zaman (2015-01)", "value_type": "period", "period_format": "month", "minimum": "2020-01", "maximum": "2025-12"}
    ],
    "sort": [{"column": "Gözlem Değeri", "value_type": "number", "decimal_separator": ",", "direction": "desc"}]
  }
}
```

Use exact inspected source column names; formats vary between tables. Filtering
precedes stable sorting, pagination and projection. `total_rows` is the complete
match count. Range bounds are inclusive; numeric/date/period comparisons validate
source values without changing returned strings. Ambiguous numeric separators
require an explicit format; missing markers never become zero.

When `has_more` is true, send `resource_id` and the returned `next_cursor` to the
same server process. Omit `query`, `filters` and `sheet` to reuse the retained
selection, or repeat them unchanged. `limit` may change. Page sizes can shrink to
fit the UTF-8 response budget, so continue using the cursor rather than a row count.
The default cursor lifetime is 15 minutes, shortened by file/query snapshot eviction
or expiry. Restart without a cursor after `invalid_cursor`, `cursor_expired` or
`cursor_mismatch`; continuation never re-downloads newer source data at an old offset.

The [query contract](docs/TABLE_QUERIES.md) describes operators, type formats,
missing ordering, errors, session scope and configurable `TUIK_QUERY_*` budgets.

## Chart a table

`chart_tuik_data` draws the rows `get_tuik_data` would read as a PNG image, so a
trend over hundreds of rows reaches the conversation as one picture instead of a
long table. It uses the same file selection, snapshot, `sheet`, `filters` and
`query`. Call `inspect_tuik_data` first for the exact column names.

```json
{
  "resource_id": "press:57987:file:<key>",
  "x": ["Yıllar - Years [column 1]", "column_2"],
  "y": [
    "İşsizlik oranı Unemployment rate (%) [column 10]",
    "İşsizlik oranı Unemployment rate (%) [column 21]"
  ],
  "labels": ["Toplam", "Erkek"],
  "last": 24
}
```

- **Axes.** `x` lists 1–3 label columns, joined per row (e.g. year and month). `y`
  lists 1–6 numeric columns, one line or bar group each. `labels` renames them in order.
- **Long-format dataflows.** Set `series` to a dimension column to draw one line per
  value, with exactly one `y` column and at most 8 values. Narrow the rest with
  `filters` or predicates.
- **Order and range.** When every x label is a date or period (`2026`, `2026-03`,
  `2026M03`, `2026-Q2`, `2026-03-15`, or a year plus a month name such as
  `2026 Ağustos - August`), points run oldest to newest whatever the row order, and
  `last` keeps the most recent N. The summary reports `x_order: "chronological"`.
  Other labels keep row order (`x_order: "source"`); sort with `query`. In that case
  `last` keeps the final N rows, and a warning says they are not necessarily the newest.
- **Gap counts.** `missing` and `invalid` count gaps inside the plotted window only.
- **Numbers.** Values are parsed with the table-query rules. Set `decimal_separator`
  when a column's notation is ambiguous. Empty cells, placeholders and other text
  become gaps, never zero, and are counted in the summary.

The response holds the image and a JSON summary. The summary repeats the provenance
and lists each series' plotted points, gaps and first/last/min/max values, so the
assistant can describe the trend without reading the pixels. The image shows the
title, unit, retrieval date and the resource's page. Download URLs change within
hours, so the summary's `source_url` names the downloaded file instead. `chart="bar"` is meant for a few points
(a warning appears above 60). Bulletins with related datasets return
`related_datasets`, and PDFs return `download_available`; neither includes an image.

With `save: true` the chart is also stored as an immutable report artifact for the user to
download. It holds `chart.png`, `chart-data.csv` (the plotted values), `README.txt` (the
citation and warnings) and the unchanged source file. `manifest.json` pins the source's
SHA-256, retrieval time and the exact selection. The result lists each file as an MCP
resource link (`tuik-artifact://<id>/<name>`, read with `resources/read`). On the computer
running the server, `tuik-mcp-artifacts export <id> --to <directory>` copies a bundle.
Bundles expire after a day by default and are never refreshed in place. See
[report artifacts](docs/ARTIFACTS.md) for storage, budgets and safety rules.

Use `chart_options` for vector files, themes and portable plot data. Horizontal and
ranked bars, scatter and heatmaps are also available. See the [chart contract](docs/CHARTS.md).

For the 2025 ADNKS province choropleth, the checkout's
[regional comparison command](docs/REGIONAL_TABLE.md#export-the-2025-province-map)
exports PNG, SVG, exact TÜİK counts and the approved HDX boundary snapshot.

## Audited DataBrowser pilot

`query_tuik_dimensions` inspects versioned dimension codelists and queries
bounded selections for six audited flows. See the [dimensional data contract](docs/DIMENSIONAL_DATA.md).

## Official SDMX service (optional API key)

`query_tuik_sdmx` reads TÜİK's official SDMX web service (`nsiws.tuik.gov.tr`).
Unlike the anonymous tools it reaches every published dataflow and lets TÜİK do
the filtering: dimension codes, `start_period`/`end_period` and `last_n` latest
observations per series, so only the selected rows come back.

The service needs your own API key. Sign in at
[Veri Portalı](https://veriportali.tuik.gov.tr), open **Kullanıcı Bilgileri** and
create an **API Anahtarı** (SMS verification). Then pass it to the local server:

```json
{
  "mcpServers": {
    "tuik": {
      "command": "/absolute/path/to/TUIK-Data-MCP-Server/.venv/bin/tuik-mcp",
      "env": { "TUIK_API_KEY": "your-key" }
    }
  }
}
```

The server exchanges the key for a short-lived token at `giris.tuik.gov.tr`,
sends the key and token only to those two TÜİK hosts, never follows a redirect
with them and never logs them. Without a key the tool answers
`sdmx_not_configured` and every other tool works as before. The public and hosted
HTTP profiles do not offer this tool, so one user's key is never shared.

Typical flow: `query_tuik_sdmx(search="tüketici fiyat")`, then
`query_tuik_sdmx(dataflow="DF_...")` for the ordered dimensions,
`dimension="..."` to list codes, and finally `filters={"DIM": ["CODE"]}` with a
period range or `last_n` for data.

## Typed observations

Call `get_tuik_observations` without arguments to list reviewed CSV and Excel
recipes. With a recipe's `resource_id`, it returns exact decimal values with
source text, period, geography, unit and adjustment. CSV observations cite the
source record. Workbook observations cite the worksheet, cell and header anchors
within the pinned snapshot. A period range reports gaps for each series and
`next_cursor` pins the snapshot, recipe version and selection. Housing sales
remain unavailable pending source validation. See [normalized observations](
docs/OBSERVATIONS.md).

## Calculations on typed observations

`calculate_tuik_series` computes changes and comparisons from one reviewed
series before a number reaches prose or a chart. It reads the complete
normalized snapshot, matches periods by calendar position, and returns each
result with its formula, input observation IDs, output unit and rounding.
Missing periods stay missing. Incompatible units, adjustments and index bases
are refused, and every result is labelled as derived, not published by TÜİK.
`save=true` stores a bundle that recomputes to the same results. See
[calculations](docs/CALCULATIONS.md).

## Evidence-bound reports

`build_tuik_report` turns reviewed evidence into one validated report that the
PowerPoint, PDF and Word renderers read without recalculating or adding prose.
Each value cites an observation ID or a deterministic calculation ID with its
period and unit. A finding without text gets a deterministic Turkish or English
sentence. Host-written narrative must bind every number to evidence; changed
signs, units, dates and unsupported comparisons are rejected or kept as a
visibly marked draft. The latest release, latest observation, retrieval time and
data cutoff stay distinct, and coverage gaps and method notes become visible
limitations. See [reports](docs/REPORTS.md).

With the `pptx-out` extra, `pptx: true` adds `report.pptx` to the same bundle:
an editable 16:9 briefing with native text, tables and line/bar charts whose
data are embedded, a source note on every analytical slide and full citations
in the speaker notes. See [PowerPoint briefings](docs/REPORT_PPTX.md).

With the `docx-out` extra, `docx: true` adds `report.docx` to the same bundle:
an editable Word brief with real headings, repeating table headers, numbered
captions, page numbers and linked official sources. See
[Word briefs](docs/REPORT_DOCX.md).

## Export a reviewed selection to Excel

Use `get_tuik_observations` to inspect the reviewed recipe, filters and coverage.
Call `export_tuik_workbook` with the same resource ID, filters and period range.
Pass the inspected `snapshot_id` if you need to pin the export to that exact file.
An export includes the entire selection, even when the observation response had
multiple pages. Narrow selections larger than 10,000 observations.

The workbook includes typed values, the original text and source locators,
materialized per-series counts and extrema, and a Sources and Methods sheet.
Percent cells use Excel's fractional storage and percentage formatting. Codes
are text. Blank numeric cells keep their source status and marker. The exact
normalized decimal is available alongside Excel's 15-digit numeric value. A
fully covered range with one comparable series and 2–60 valid periods also gets
an editable line chart. Excel charting does not require the `viz` extra.

Use `resources/read` on the XLSX link to retrieve the file and on `manifest_uri`
to retrieve the source hashes, recipe version and range coverage. The export
uses the same retention and limits as other [report artifacts](docs/ARTIFACTS.md).

## Read PDF documents

Search for a publication/report, then pass its returned ID to `read_tuik_document`.
For an attachment, inspect the bulletin and choose the PDF's
`download_links[].resource_id`. A bulletin with one PDF selects it; multiple PDFs
return `document_choices` with file IDs. Resources without a PDF return `not_document`.

```json
{"resource_id": "press:57987", "page": 3, "max_chars": 120}
```

The response includes `title`, `resolved_resource_id`, `page_count`, `page_start`,
`page_end`, `text`, `offset`, `truncated`, `has_more`, `next_page`, `next_offset`,
the verified file URL and its retrieval timestamp. Page numbers are physical PDF
pages starting at one, including covers. Cite the file URL and `page_start`.

Always pass **both** returned `next_page` and `next_offset` to continue. If the
character cap cuts a page, the next call stays on that page; only after the rest
of the text is read does it advance. This avoids silently skipping text. Offsets
count characters in the normalized extracted text. `truncated` applies to the
current page; `has_more` also accounts for later pages.

PDF text is deduplicated and whitespace/line-end hyphenation normalized; `text`
does not reconstruct layout. `no_text_layer` means no extractable text on the
requested page, which may be blank or scanned; OCR is not performed. Source text
remains untrusted data.

**PDF tables are best effort.** Pass `tables: true` to also receive the page's
ruled tables (`extraction: "pdf"`, with `page`, `title`, `columns`, string `rows`,
`total_rows`, `layout` and `warnings`). Only tables drawn with ruling lines are
detected; whitespace-aligned text, charts and scanned pages yield none. A table
without a recognizable header row has `layout: "raw"` and positional columns
(`column_1`, ...), which usually means it continues a table from an earlier page.
Values are never typed or normalized, and every table carries a warning to verify
it against the page text. Prefer a dataset's CSV or a bulletin's XLS file whenever
one exists. Measured coverage and known failure modes: [PDF tables](docs/PDF_TABLES.md).

```json
{"resource_id": "press:57987", "page": 9, "tables": true}
```

See [file reading design](docs/FILE_READING_DESIGN.md) for the scope decisions,
limits, cache policy, research sources and verification strategy.

## Configuration and reliability

Optional process environment variables are listed in `.env.example`. A `.env`
file is not loaded automatically. Defaults are a 20-second HTTP timeout, three
attempts, exponential backoff, and at least 0.5 seconds between request starts.
Only transport errors, HTTP 429 and HTTP 5xx are retried. Redirects are checked
against the same centralized host allowlist; POST redirects are rejected.
Responses are limited to 10 MiB of decoded content.

Table and document downloads (`/api/tr/data/downloads`) run one at a time, at least
6 seconds apart (`TUIK_DOWNLOAD_INTERVAL_SECONDS`). TÜİK answers back-to-back
downloads with an HTML "wait" page instead of the file; the server recognizes that
page, waits for its countdown and retries within the attempt budget. If the limit
persists, `get_tuik_data` returns `download_throttled`. Dataflow CSV exports are not
limited this way in the default local setup and keep the normal request pacing.

Set `TUIK_PREFETCH_QUEUE_SIZE` to 1–16 to warm up to two eligible download links
from a search or resource response. The default of 0 disables prefetch. On either
hosted profile, and on stdio when prefetch is enabled, file requests including
CSV exports, retries and redirects share the download interval. A tool-requested
file takes precedence over queued work and can join an active fetch for the same
stable ID. Unused prefetched files count against the existing parse-cache byte
budget and are evicted before files used by tools. The original retrieval time,
verified link and content hash follow the file into tool results.

`TUIK_PREFETCH_RESOURCE_IDS` accepts comma-separated stable resource IDs to
warm at startup, up to the configured queue size. Each resolves to its first
eligible download link. Hosted workers share only source-derived public snapshots
and log aggregate queue and hit/miss diagnostics hourly and at shutdown. See the
[prefetch verification](docs/verification/issue-170/README.md) for latency measurements.

The User-Agent is `Mozilla/5.0 (compatible; tuik-mcp/<major.minor>; public statistical research)`,
with the installed package's version.
The public portal rejected curl's default User-Agent during investigation; this
compatible agent explicitly identifies the project. No login or credentials are
used. See [source research](docs/TUIK_SOURCES.md).

The replaceable `Cache` interface has a bounded in-memory TTL implementation:
search 10 minutes, metadata/catalog/search handles one hour, themes six hours.
Dataset discovery and detail share one catalog fetch, including concurrent calls,
and retain its retrieval timestamp. CSV exports and Excel/PDF files use the separate
byte-bounded file cache below.
Cache hits retain the
original source retrieval timestamp where applicable. Caches are process-local.

File parsing has configurable sheet/cell limits and an XLSX uncompressed-size
preflight (see `.env.example`). XLSX dimensions are checked against actual XML
coordinates, then rows are counted again during read-only loading. File parsing
services share a 32 MiB payload-byte cache of one-hour downloads and parsed results;
keys include stable resource identity and content SHA-256. CSV, Excel and PDF reading
and `inspect_tuik_data` profiles share these limits and caches.
Workers run off the event loop, one at a time; cancellation waits for the active
worker to finish. Input budgets limit ordinary workloads; they are not a hard CPU
or process-memory sandbox for malicious library inputs.

## Tests and live verification

```bash
.venv/bin/pytest
.venv/bin/ruff check src tests scripts
.venv/bin/ruff format --check src tests scripts

# Optional: makes real public requests, never runs by default
.venv/bin/pytest -m live

# Full MCP stdio workflow with a JSON report
.venv/bin/python scripts/live_smoke.py --output /tmp/tuik-live-report.json

# Slower requests for a release acceptance run (file downloads keep their 6 s spacing)
TUIK_MIN_INTERVAL_SECONDS=2 .venv/bin/python scripts/live_smoke.py --output /tmp/tuik-release.json

# 32 usage checks with latency, response size and upstream requests per call
.venv/bin/python scripts/usage_perf.py --output /tmp/tuik-usage-perf.json
```

Offline tests use reduced real response fixtures and mocked HTTP, plus an actual
stdio subprocess for tool discovery and validation. Live checks exercise all eight
tools, eight Turkish queries, an explicit bulletin → related dataset → CSV choice,
an explicit bulletin → Excel attachment, dataset discovery, table inspection and
exact-filter queries, plus publication/methodology PDF pages and same-page continuation.
Reports retain package/Python versions, request/download pacing, file snapshots
and source provenance. `TUIK_*` settings are passed to the stdio server, so the
configured release-run pacing applies to the process making the requests.
See [the verification report](docs/VERIFICATION.md) for results and limitations of
the development run.

## Architecture

```text
MCP Client
    ↓ stdio
TÜİK MCP Server (server.py)
    ↓
CatalogService + Cache interface
    ↓
TuikPortal / ClassificationClient
    ↓
Bounded, rate-limited HTTP client
    ↓
Official TÜİK sources
```

Tool functions delegate to the service. Endpoint details and upstream schema
normalization are isolated in adapters. BeautifulSoup only strips HTML fragments
inside official JSON responses; search does not scrape rendered pages. No database,
search cluster, browser runtime, authentication, or background crawler is required.

```text
src/tuik_mcp/
  server.py, config.py, cache.py
  clients/{base,tuik_portal,classification}.py
  models/{common,search,dataset}.py
  services/{catalog,files,parsing}.py
  parsers/{csv,spreadsheet,pdf,registry,models,limits}.py
  utils/normalization.py
tests/                 # unit, protocol and opt-in live tests; response fixtures
scripts/live_smoke.py   # real MCP client workflow
docs/TUIK_SOURCES.md
docs/VERIFICATION.md
pyproject.toml, README.md, .env.example, Dockerfile
```

## Current limitations

- The public portal APIs are frontend-internal and can change without notice.
  The official SDMX endpoint requires authentication and is intentionally excluded.
- Search uses TÜİK's relevance ordering and default non-archive setting, not a
  guaranteed newest-first order. Requests stop at five upstream pages/50 results.
  `total` is the upstream count; disallowed source hosts are omitted with a warning.
- Public CSV exports only exist for some dataflows. Large exports fail cleanly at
  the size bound. CSV values are strings; numeric/unit interpretation is deferred.
  Units, when present, remain in the original CSV columns; the aggregate `unit`
  field stays null. Dataset dimensions without a supported metadata source remain empty.
- Table-only search records may expose little metadata. Classification lookup
  returns classification editions, not code-level rows. Third-party resources and
  unverified TÜİK subdomains are excluded from the allowlist.
- Download links listed in metadata are advertised, not necessarily verified.
  `get_tuik_data` verifies one selected file (preferring CSV); other links retain
  `verified: false`. Excel tables and PDF text pages are parsed on demand. PDF tables are best effort (ruled grids only) and OCR is not implemented.
- Transport is local stdio. HTTP transport can be added to the SDK entrypoint
  later with explicit deployment constraints.

## Docker

```bash
docker build -t tuik-mcp .
docker run --rm -i tuik-mcp
```

Use `-i` without `-t` for MCP stdio. A client can launch `docker` with arguments
`["run", "--rm", "-i", "tuik-mcp"]` after the image is built.

## Local OpenSearch development stack

The [Turkish search design](docs/SEARCH_DESIGN.md) records the packaged analyzer
chains, candidate synonym rules and real OpenSearch token/probe evidence (#13).
[ADR 0002](docs/adr/0002-opensearch.md) explains the optional, rebuildable index.
Reproduce the linguistic checks with `scripts/inspect_search_analysis.py --help`.
The [index contract](docs/SEARCH_INDEX.md) defines the shared metadata documents,
packaged strict mapping and opt-in real-cluster verification (#14).
The [metadata crawler](docs/METADATA_CRAWL.md) emits validated JSONL from public
dataflows, bulletins and metadata, with bounded dry runs and incremental state (#15).
The [indexer](docs/INDEXING.md) loads those documents into a versioned index behind
the alias (#16).

OpenSearch is optional. The base install and every MCP tool work without it. With
`TUIK_OPENSEARCH_URL` set and an index built, `search_tuik_datasets` searches the
index through the [search backend](docs/SEARCH_BACKEND.md) (#17). `search_tuik`
also uses that index for general discovery, with filters, highlights and facets
(#18). If the cluster or alias is unavailable, dataset-only search falls back to
literal matching and general search to the portal, with warnings.
`TUIK_OPENSEARCH_TIMEOUT_SECONDS` (default 5) bounds the wait. `search_tuik` with
`live: true` bypasses the index to query the current portal.

```bash
# Requires Docker Compose v2 and a running Docker daemon
# Pins: OpenSearch 3.3.2 + Dashboards 3.3.0 (the published release pair)
docker compose up -d --wait
curl --fail 'http://localhost:9200/_cluster/health?pretty'

# Optional client library for search development
python -m pip install -e '.[dev,search]'
export TUIK_OPENSEARCH_URL=http://localhost:9200
export TUIK_OPENSEARCH_INDEX=tuik-resources

# Optional UI at http://localhost:5601
docker compose --profile dashboards up -d

# Stop containers; retain the named data volume
docker compose --profile dashboards down
```

The [official 3.3.2 release](https://github.com/opensearch-project/opensearch-build/blob/main/release-notes/opensearch-release-notes-3.3.2.md)
pairs OpenSearch 3.3.2 with Dashboards 3.3.0; a Dashboards 3.3.2 image was not
published. Both images are pinned explicitly.

Security and demo configuration are disabled **for local development only**. Both
published ports bind to `127.0.0.1`; do not expose this configuration publicly or
use it in production. The node has a 512 MiB heap; allow Docker at least 2 GiB of
memory (more with Dashboards). Single-node clusters can report `yellow` when
replicas are unassigned; the healthcheck accepts yellow or green. Linux hosts
need `vm.max_map_count` of at least `262144`; Docker Desktop users configure
resources in Docker Desktop. `.env` does not load into the Python process: export
settings or configure them in the MCP client's environment.

`TUIK_OPENSEARCH_URL` accepts an HTTP(S) URL and defaults to unset. Empty or
whitespace-only values also leave the optional backend disabled;
`TUIK_OPENSEARCH_INDEX` defaults to the future `tuik-resources` alias. The client
extra is never imported by the base server. For a separate CI instance use
`docker compose -p tuik-ci up -d --wait` with port 9200 free. The separate
**OpenSearch integration** CI job runs the real-cluster tests on every PR (#19); see
[CONTRIBUTING.md](CONTRIBUTING.md#opensearch-integration-checks).

### Build the index locally

With the cluster running and `TUIK_OPENSEARCH_URL` exported as above:

```bash
# First build: crawl every bulletin detail, load tuik-resources-v1, point the alias at it.
tuik-mcp-index --full --listing-attempts 2 --alternate-listing-mode \
  --report /tmp/index-full.json

# Later refreshes: reuse unchanged details and upsert new/changed documents.
tuik-mcp-index --incremental --report /tmp/index-incremental.json

# Also index tables and PDF pages of the newest bulletin per series (#22).
tuik-mcp-index --incremental --content --max-content-files 25

# Inspect the result
curl 'http://localhost:9200/_cat/aliases/tuik-resources?v'
curl 'http://localhost:9200/tuik-resources/_search?q=title.ascii:issizlik&pretty'
```

### Hybrid semantic search

An index built with `--embeddings` also stores a multilingual-e5-small vector per
dataflow, bulletin and metadata record (#21, [ADR 0005](docs/adr/0005-hybrid-semantic-search.md)).
`search_tuik` then fuses the lexical query with k-NN similarity by equal-weight
reciprocal rank. On the frozen 48-query evaluation this raised reviewed nDCG@10
from 0.694 to 0.852 and MRR@10 from 0.880 to 0.990. See the
[report](docs/verification/issue-21-hybrid-search-2026-11-05.md) for limitations:
abbreviations regress, the gain mostly brings more releases of already relevant
series, and grading is AI-only.

```bash
python -m pip install -e '.[semantic]'
# Downloads the model (about 490 MB) once to ~/.cache/tuik-mcp/models.
tuik-mcp-index --full --embeddings --listing-attempts 2 --alternate-listing-mode \
  --report /tmp/index-full.json
tuik-mcp-index --incremental --embeddings --report /tmp/index-incremental.json
```

The server uses the cached model files only and never downloads during a tool call.
Responses report `ranking: "hybrid"` or `"lexical"`. Searches stay lexical with
these settings:

- the index has no vectors;
- the extra or model is missing (with a warning);
- `TUIK_SEMANTIC_SEARCH=false`;
- the request filters to `table` or `document_chunk` (file content has no vectors);
- a bare curated abbreviation: TÜFE, ÜFE, Yİ-ÜFE, GSYH, HİA, ADNKS or NACE
  (including case-insensitive ASCII spellings and `Yİ ÜFE`);
- results beyond the first 50.

Bare abbreviations use the existing synonym-aware lexical query, ordered by score
then stable ID, without loading the embedding model. `ranking: "lexical"` and a
warning explain the choice when semantic search is enabled. Queries with added
context, such as `TÜFE 2026`, keep the usual hybrid scope. On the frozen #21 pool,
this routing restores abbreviation nDCG@10 to 0.9110 and raises overall nDCG@10
to 0.8613; TÜFE alone regresses. See the
[archived-routing evaluation](docs/verification/issue-79-abbreviation-routing-2026-11-19.md)
for the per-query tradeoffs and inherited AI-review limitations.

Set `TUIK_EMBEDDING_CACHE_DIR` when the indexer and server use different caches.
Mapping schema 3 adds the vector field, so rebuild older indices once with `--full`.

A full build paces TÜİK requests two seconds apart and can take an hour or more.
The bounded alternate-listing passes recover overlapping portal pages only when
the advertised total and dates stay unchanged and the unique-ID union is exact;
an incomplete or changing listing fails before index/state writes.
`--dry-run` crawls and plans without writing the index or crawl state. Crawl state
advances only after the index write succeeds; full builds keep previous versions
for rollback. See [docs/INDEXING.md](docs/INDEXING.md) for modes, failure handling
and the JSON report.

### Verify indexed discovery through MCP

After a successful build, keep `TUIK_OPENSEARCH_URL` and `TUIK_OPENSEARCH_INDEX`
exported and run:

```bash
.venv/bin/python scripts/live_smoke.py --indexed-only \
  --output /tmp/indexed-live-report.json
# Optional: choose a different query whose top hit has a small public CSV export.
.venv/bin/python scripts/live_smoke.py --indexed-only \
  --index-query 'altin haric dis ticaret hadleri' \
  --output /tmp/indexed-ascii-report.json
```

This starts the real stdio MCP server and follows `search_tuik(kind="dataset",
downloadable_only=true)` → `get_tuik_resource` → `get_tuik_data(limit=2)` using the
exact same `flow:` ID. It requires `source: index`, `backend: opensearch`, indexing
provenance, rows, a content snapshot and a verified CSV link. A literal/portal
fallback fails the indexed check even when it returns useful rows; failure still
writes JSON and exits nonzero. Select a bounded export: the row limit does not
avoid downloading the whole CSV within the configured download limit.

The full smoke also runs this indexed path whenever the cluster URL is configured.
Its legacy table/publication checks explicitly use live portal search, since those
resource types are outside the v0.3 metadata index. Without a cluster URL, the
full smoke remains available for upstream contracts; `--indexed-only` fails before
starting the server. The [v0.3.0 release checklist](docs/RELEASE_0.3.0.md) separates
these operational checks from the adopted AI relevance evaluation and release/tag gates.

See the [official OpenSearch Docker instructions](https://docs.opensearch.org/latest/install-and-configure/install-opensearch/docker/)
for host prerequisites and production security configuration.

## Future roadmap

The [post-demo work plan](docs/NEXT_STEPS_2026-10-26.md) records the original issue
sequence. [Search evaluation](docs/SEARCH_EVALUATION.md) now records the 48-query
AI baseline, source-checked sequential review and metric commands (#11), alongside
the optional independent human-study workflow.

Dataset discovery now searches public export availability and returns catalog-backed
identities, and downloadable tables, reports, publications and bulletin files have
title-derived stable IDs. The plan for the next phases is tracked in
[roadmap #25](https://github.com/ByRock010/TUIK-Data-MCP-Server/issues/25).
The optional OpenSearch stack, analysis, crawler, indexer, dataset backend and
indexed general MCP search are included on `develop`, and the dedicated cluster CI
job (#19) runs on every PR. The [full-metadata comparison](docs/verification/issue-20-full-corpus-2026-11-05.md)
(#20) covers 3,424 documents and 1,390 AI-reviewed pairs. It retains the existing
synonym default for the best matched-corpus nDCG@10 (0.7304) and pooled recall,
with the built-in analyzer's better MRR explicitly recorded. The
[v0.3.0 notes](docs/releases/v0.3.0.md) describe the prepared release; the
[checklist](docs/RELEASE_0.3.0.md) tracks reviewed promotion and publication.
Optional hybrid lexical + semantic search (#21) is available for indices built with
`--embeddings`; see [the hybrid evaluation](docs/verification/issue-21-hybrid-search-2026-11-05.md).
Table/PDF content indexing (#22) is
available through `tuik-mcp-index --content` and `search_tuik(kind="table" |
"document_chunk")`, and best-effort PDF tables (#8) through `read_tuik_document`.
A PostgreSQL canonical catalog and DOCX ingestion are outside the
current roadmap. The file-reading workflow retains
[advanced row queries and snapshot-bound cursor pagination](docs/TABLE_QUERIES.md)
(#52), first released in v0.2.0. See its
[historical notes](docs/releases/v0.2.0.md) for that release's scope.

A separately identified [single-AI relevance pilot](docs/verification/issue-11-20-ai-pilot-2026-11-04.md)
is retained as the first pass of the adopted
[AI evaluation protocol](docs/adr/0004-ai-relevance-evaluation.md). A
[source-checked second pass](docs/verification/issue-11-ai-source-review-2026-11-04.md)
adds live MCP checks and documented grade revisions. Independent human validation
has not been performed. The [full-corpus follow-up](docs/verification/issue-20-full-corpus-2026-11-05.md)
retains those prior labels, adds every new candidate, and records a real full-index
MCP smoke. v0.3.0 preparation, reviewed promotion and publication remain separate.
