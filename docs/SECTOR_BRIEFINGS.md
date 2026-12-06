# Sector briefing packs

The `sector_briefing` MCP prompt provides a pinned example for each sector. Its
response contains scope guidance and the exact arguments for `build_tuik_report`.
The report tool resolves the reviewed observations and calculations once. One
manifest links the canonical `report.json`, editable `report.xlsx` and
`report.pptx`, and searchable `report.pdf`. All three renderers read the same
JSON bytes and use the same source and snapshot IDs.

## Replay an example

### From a clean checkout

The reviewed TÜİK responses for all three examples are retained in
`tests/fixtures/sector_briefings`. The replay serves only those bytes, so it
needs no network access and still works after TÜİK republishes a pinned file:

```sh
python -m pip install -e '.[pptx-out,pdf-out]'
python scripts/replay_sector_briefing.py /tmp/sector-briefings
```

It writes `report.json`, `report.xlsx`, `report.pptx` and `report.pdf` for
every sector in Turkish (publication theme) and English (institutional theme),
and exits non-zero unless each example returns `ok` with all three formats.
`--sector` and `--language` select one example. Values, sources, snapshot IDs
and report IDs match the reviewed record. Each source keeps the time TÜİK
served it, as recorded with the retained response, in the evidence, timeline
and limitations. The files' own document dates are that same time, so a replay
gives the same bytes on every run. The printed summary lists the time of the
replay separately, as `replayed_at`.

### Through an MCP client

1. Install the [PowerPoint and PDF extras](INSTALLATION.md) in the MCP server's
   existing environment.

   ```sh
   python -m pip install -e '.[pptx-out,pdf-out]'
   ```

2. In the MCP client, choose `sector_briefing` with one of the options below.
   Set `language` to `tr` or `en` and `theme` to `publication` or
   `institutional`. Run the returned `build_tuik_report` arguments, which
   enable XLSX, PPTX, and PDF. Clients without a prompt menu can request the
   prompt with the MCP `prompts/get` method.
3. Open the artifact manifest and read the three format resources. Keep
   `report.json`, `report-recipe.json`, and the retained source files with them
   when preserving the example.

This path reads the current official files. The digest pins are checked as each
source is read. TÜİK replaces a monthly dataflow file when it publishes a new
month, and the tool then returns `snapshot_changed` without a bundle. Use the
checkout replay for the reviewed example. Before re-pinning, record the current
responses with `--record DIR`, review the new bytes and values, then replace
the retained set and the pins together.

| Sector | Pinned selection | Scope to verify |
| --- | --- | --- |
| `finance` | Türkiye, October 2026 CPI index and annual change, seasonally adjusted unemployment rate, and its year-over-year difference. | Index base 2025=100. The index level, inflation and unemployment percentages, and the difference in percentage points occupy separate rows. The national labour series gives no provincial estimate. |
| `manufacturing` | Türkiye, September 2026 manufacturing change and contribution from the industrial production workbook, plus the annual 2025 export unit value index excluding gold. | The manufacturing source is calendar adjusted and based on 2021=100. The annual trade index uses 2015=100 and is expressed on a US dollar unit-value basis. Keep the periods, index bases and adjustment status separate. A matching original production series and export amounts are outside the pack. |
| `local_policy` | Ankara province, 2025 male resident population and total age dependency, with an annual age-dependency trend. | The population workbook cell covers male residents. Province, district and NUTS geography are distinct. Monthly provincial unemployment and unpublished regional breakdowns are outside the pack. |

The workbook includes a briefing, typed evidence cells, exact decimal text, and
a source sheet. Percentages are numeric percentage cells. Percentage points
retain their raw magnitude and carry a points format. Missing values remain
blank with their published status. Each evidence row keeps the periods that
define it: a change's reference period, an extremum's calculation window and
every tied result period, and a chart point's series window. Local-policy
labels name Ankara province (`Ankara ili`) in both languages, so a row or chart
line shared on its own still states its geography. The presentation contains native charts and
tables. In the PDF, source citations are clickable and chart values stay tied
to their published units.

## Apply an institutional theme

Set `spec.theme` directly in any report request. For example:

```json
{
  "preset": "institutional",
  "header": "Research and policy"
}
```

The institutional preset changes the heading size and uses a slate-blue accent.
Office outputs use Arial. PDF uses the bundled DejaVu Sans fonts. The standard
publication preset keeps the familiar publication colors and typography.
`header` is optional plain text of up to 44 characters. To include a logo, set
`logo_png` to base64-encoded, single-frame PNG bytes of at most 8 KiB and
160 × 64 pixels. The server re-encodes the pixels and removes image metadata.
The workbook embeds its logo on the briefing sheet. The PDF and presentation
repeat it in the header. The theme accepts built-in presets and literal text
and image data.

See the [review protocol](verification/issue-85/protocol.md) for the external
representative-user review and the [replay record](verification/issue-97.md)
for the repository checks.
