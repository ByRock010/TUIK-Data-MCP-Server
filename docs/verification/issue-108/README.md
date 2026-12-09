# Office handoff pilot

29 November 2026 · [#108](https://github.com/ByRock010/TUIK-Data-MCP-Server/issues/108)

Use the host's Google Drive and Sheets connection for optional XLSX handoff.
One tested workflow can turn a portable workbook into a private native
spreadsheet, verify it and update two managed cells in the same file. Keep
PPTX portable when editable charts are required. Repeated operator demand
is still unmeasured, so defer an office credential stack in the MCP server.

| Route | Capability and permissions | Result |
| --- | --- | --- |
| Portable XLSX / PPTX | Local immutable files with an artifact manifest. No office account. | Local readback found a workbook chart and six slides with an editable chart. The user must handle upload and any further update. |
| Google Drive + Sheets | Drive converts the XLSX. Sheets reads values and updates a bounded native range. For a dedicated app, Google recommends the per-file delegated `drive.file` scope; these tests used the host-managed connection. | Import, readback and in-place retry verified. The chart stayed a native object. |
| Google Drive + Slides | Drive converts PPTX. The Slides API edits native presentation objects; a Sheets chart can be linked separately. The same per-file scope is available. | Six slides, Turkish text, values, tables and the source note survived API readback. The editable chart became a raster image in this conversion. |
| OneDrive + Excel | Graph can upload both packages and update supported business-hosted Excel workbook ranges through a persistent delegated session. File upload and workbook session list delegated `Files.ReadWrite`. Workbook session does not support personal Microsoft accounts or application permissions. | Excel for Mac rendered the synthetic XLSX, and a separate blank workbook preserved an adjacent note across repeated cell edits. Cloud access prevented a completed OneDrive round trip. |
| OneDrive + PowerPoint | Graph can store and replace PPTX bytes by drive item ID. Its v1.0 endpoint index has no general slide or shape authoring surface. File replacement applies to the complete package. | Documented capability. Native edit and conversion fidelity remain untested. |

Primary API references for [Drive conversion](https://developers.google.com/workspace/drive/api/guides/manage-uploads),
[Sheets scopes](https://developers.google.com/workspace/sheets/api/scopes),
[Sheets update](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/batchUpdate),
[Slides update](https://developers.google.com/workspace/slides/api/reference/rest/v1/presentations/batchUpdate),
[Graph file upload](https://learn.microsoft.com/en-us/graph/api/driveitem-put-content?view=graph-rest-1.0),
[Excel session](https://learn.microsoft.com/en-us/graph/api/workbook-createsession?view=graph-rest-1.0)
and the [Graph endpoint index](https://learn.microsoft.com/en-us/graph/api/overview?view=graph-rest-1.0).

## Reproduce the Google pilot

Generate the files with the real workbook and PowerPoint exporters and the
synthetic labour rows used in report tests. The mock catalogue explicitly
labels the workbook and briefing as synthetic and uses the matching labour
dataflow ID. The URL identifies the flow, and the values are illustrative.

```sh
python -m pip install -e '.[dev,pptx-out]'
PYTHONPATH=src:tests python docs/verification/issue-108/prepare.py /tmp/new-office-pilot
```

The preparation script checks both portable files against their manifest
hashes and writes a local evidence summary. Keep using this same output directory
throughout the import and any retry.

### Import once and recover an existing file

Use a private folder in My Drive owned by the current account. Compute the title
`TÜİK pilot · <xlsx SHA-256>` from `local-evidence.json`. Query Drive
`files.list` for the exact title and parent with `trashed = false`. Include all
matches so a shared file or a duplicate can stop the operation. Resolve
pagination before planning, and stop on an incomplete Drive search.

Save these responses in a local JSON file.

| Field | Contents |
| --- | --- |
| `folder` | Drive `files.get` fields `id,mimeType,ownedByMe,shared,trashed` for the destination. |
| `listing` | Drive result with `files` and `incompleteSearch: false` after all pages. Per file request `id,name,mimeType,ownedByMe,shared,trashed,parents`. |
| `metadata`, `sources` | If a match exists, its Sheets metadata with tab IDs and rows from `Sources and Methods!A1:B22`. |

```sh
python docs/verification/issue-108/plan_import.py /tmp/new-office-pilot /tmp/import-readback.json
```

The first empty lookup records a local attempt and emits `import_once` with the
title, destination and native MIME type. Send that conversion once through the
connected host. After a timeout, repeat the lookup and the planner. The planner
cannot issue another create while the local attempt is unresolved. After a
unique private match passes the manifest readback, `reuse` returns the file and
Analysis tab binding for the update planner. Future retries must resolve to the
same binding. Keep the attempt and binding records together with the prepared
files. Drive does not accept pre-generated IDs for conversions, so this recipe
uses one operator and one output directory as its coordination boundary.

Import XLSX to native Sheets. Read its file ID, parent, privacy and owner-filtered
match. Read native sheet IDs, `Normalized Data!A1:S4`, `Sources and Methods!A1:B22`
and the `Analysis` chart ID. The synthetic exact decimals are `8.4`, `8.1` and
`8.0`, with numeric percentage storage `0.084`, `0.081` and `0.08`.
The chart remained native. The Turkish strings, source locator, source digest
and the original artifact's manifest URI survived.

To test update isolation, put a synthetic user note in `Analysis!D5`. Read
`Analysis!A5` and `Analysis!B5` immediately before planning the update. Use
`spreadsheets.get` with the query parameters below. Grid data distinguishes a
blank cell from a formula that displays an empty string. The planner also
checks the returned file, sheet and both cells' coordinates.
[Sheets grid reads](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/get) ·
[Cell values](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/cells)

```text
ranges=Analysis!A5&ranges=Analysis!B5
fields=spreadsheetId,sheets(properties(sheetId,title),data(startRow,startColumn,rowData(values(userEnteredValue,effectiveValue))))
```

Give
[plan_update.py](plan_update.py) a JSON document with these fields.

| Field | Value |
| --- | --- |
| `binding` | Object with the original `spreadsheet_id`, native `analysis_sheet_id` and workbook `manifest_uri`. |
| `owned_matches` | Drive `results` array returned by the owner-filtered exact-title lookup. |
| `metadata` | Sheets metadata including `spreadsheetId`, tab titles and tab IDs. |
| `sources` | Readback rows from `Sources and Methods!A1:B22`. |
| `current` | The grid response above, with two anchored ranges even when the cells are blank. |

```sh
python docs/verification/issue-108/plan_update.py /tmp/owner-and-sheet-readback.json
```

The script plans a Sheets `batchUpdate` that sets only `Analysis!A5:B5` on
the bound ID. Send it through the connected host when `requests` has entries.
Read back `A5:D5`, chart metadata and owner-filtered results. A fresh read of
the recorded marker yields an empty request list. Formulas and other existing
cell values cause the plan to refuse the write. The November pilot's two
writes returned the same remote ID and preserved the chart and the user note
in D5. The grid preflight and no-op retry are covered by local fixture tests.
Sheets offers atomic write batches. This preflight is for one pilot operator
because a live coeditor can change the managed range between read and write.

Import PPTX to native Slides in the same private folder for comparison.
Check the page element types and read the source slide, chart caption and
table. The imported chart is an image. Use the original PPTX to keep native
PowerPoint chart editing. Google evidence is from API object and value
readback. Slide layout and rendered Google workbook appearance remain
unverified.

## Import recovery replay

On 8 December 2026, the connected host imported a freshly prepared synthetic
workbook into a private folder. The first plan emitted one conversion. Drive
then returned exactly one owned match. Two subsequent plans recovered the same
spreadsheet and Analysis tab IDs. A bounded update wrote the manifest marker
and the next plan returned zero requests. The native chart retained its ID and
the note in `Analysis!D5` remained unchanged. API readback also preserved the
three numeric percentages, their exact decimal strings, the Turkish labels and
the labour flow locator. Google-rendered layout was outside this API replay.

## Microsoft verification

In Excel for Mac 16.115, a new blank workbook displayed the synthetic
January–March percentages as numeric values, the Turkish labels and the
source note. A native chart plotted the three monthly rates. Writing the
same value twice in `B5` preserved the synthetic note in `D5`. A separate
XLSX recreated from these test values opened in the same application and
displayed the table and all three chart points. Excel opened it read-only
and required a sensitivity label to edit it. The original blank workbook's
edits were verified in the active session.

Microsoft 365 sign-in succeeded. Excel for the web requested another sign-in
and the account's OneDrive host could not be resolved from the test browser.
The cloud upload and persisted remote update remain unverified, as does
PowerPoint conversion. The test used only new synthetic workbook content.


### Provider decision

Use the host-composed Google Sheets path for the one-provider pilot. The Google
import kept a native chart and the verified values and provenance, and the
update targets the bound file and two managed cells. Use the portable XLSX and
PPTX for Microsoft users. Defer a OneDrive pilot until an account with a working
tenant can complete the upload and persistent readback, and there is recurring
demand for that path. The current evidence supports keeping Office credentials
with the host connection.
