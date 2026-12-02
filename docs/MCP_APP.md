# Optional labour explorer

`explore_tuik_labour` opens an interactive chart and accessible table in an
MCP Apps host. It explores the audited monthly unemployment rate for
Türkiye, ages 15+, for the total, women, and men. Choose the original or
seasonally adjusted series and a window of 2–36 available months. Calendar
adjustment is unspecified by this source recipe. Gaps stay blank in the
CSV and are shown with a dash in the table.

Enable the app in the existing stdio server with the reviewed Python SDK
and the chart renderer.

```sh
python -m pip install -e '.[viz]' 'mcp==1.30.0'
TUIK_ENABLE_MCP_APP=1 tuik-mcp
```

Set the same environment variable in the host's stdio configuration. This
adds one tool and one `ui://tuik/labour-explorer` resource. The app uses
the same server-rendered PNG, ChartSpec, plotted CSV and artifact manifest
as the chart service. The tool returns inline PNG, structured and JSON
text, and standard resource links. Use `resources/read` for file bytes
from a text-only client. The visible table uses the original CSV strings
from the current bundle. The source file in the same bundle retains the
publisher's original number notation and precision.

The view is a packaged HTML resource with a hash-pinned script and no
network assets. The view accepts messages from its embedding parent and
correlates requests by generated ID. It calls the fixed explorer tool with
typed choices. The CSV button reads only the current bundle's known
`chart-data.csv` link. Saving directly is offered when the host advertises
MCP App file downloads. The resource bridge can still retrieve and show
the CSV for copying in hosts without that capability.

## Replay

```sh
python -m pytest -q tests/test_mcp_app.py
```

The stdio replay uses the Python MCP SDK `ClientSession` 1.30.0 and a recorded
catalog with synthetic labour observations in the audited schema. It verifies
opt-in discovery, the resource MIME type and content policy, filtering and
equivalence of table, ChartSpec, inline PNG and saved files.

To try a browser host locally, run the isolated test server with the same
fixture and allowed loopback origin. Its HTTP endpoint is for verification.

```sh
python -m pip install -e '.[hosted,viz,dev]'
python tests/mcp_app_server.py --http
```

From the [official reference host](https://github.com/modelcontextprotocol/ext-apps/tree/87bcdc8cb626d214917f7485595169d1540db61d/examples/basic-host)
checkout, run `npm ci` followed by
`SERVERS='["http://localhost:3001/mcp"]' npm run start -w examples/basic-host`.
Open `http://localhost:8080`, select `explore_tuik_labour` and call it.
Choose **Arındırılmamış**, **Kadın** and **2**, then apply. The fixture shows
`10.3` for `2026-03` and `10.4` for `2026-04` in the table and selected CSV.

Verified on 29 November 2026 with Basic Host 2.1.0 at the pinned commit,
Chrome 158.0.8127.88, and the synthetic source above. The initial comparison,
keyboard submit, visible focus, updated chart and CSV readback passed. The
desktop and 430-pixel-wide layouts were visually inspected. Basic Host did
not advertise native file downloads. The preview showed the bytes retrieved
via the host's resource bridge. Other interactive hosts and their download
support are outside this verification.

A separate read against the official CSV returned the three series for July
through September 2026 with snapshot
`sha256:a03a26b5baa6a8ab69ea6570cea3844ad8dc7cf556884c1628ef2b9a1708b6d5`.
Some values in that CSV already contain long decimal strings without a
published precision field. The view keeps the plotted CSV representation
and the source file keeps the exact original strings.
