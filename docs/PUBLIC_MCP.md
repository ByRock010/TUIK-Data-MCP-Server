# Public TÜİK MCP preview

The `tuik-mcp-public` entry point serves Streamable HTTP at `/mcp`. It exposes
the same fifteen tools as the local server, plus the `tuik-artifact://` resource
for saved calculations, charts, workbooks and reports. Each saved file also has
an HTTPS `url` at `/artifacts/<artifact_id>/<name>` that any browser or client can
download. Each data result includes its source URL: the official bulletin or data
browser page, with the exact export in `file_url`. The preview serves data without
asking users to sign in.

Saved artifacts are shared by everyone who can reach the server. Their IDs are
unguessable, but anyone holding a link can read the file until it expires six
hours later. Restarting or redeploying the worker removes all of them. Do not put
personal or confidential text in report specifications.

## Deploy on Render

After the deployment PR reaches `master`, connect the GitHub repository to
Render from **New → Blueprint**. Select `master` and apply `render.yaml`.
The Blueprint runs `Dockerfile.public` on one Free web instance in Frankfurt,
checks `/readyz`, and deploys updates to `master` after GitHub CI passes.
The service uses `RENDER_EXTERNAL_URL` and `PORT` supplied by Render.

Copy the service's HTTPS URL from the dashboard and append `/mcp`. For a custom
domain, set `TUIK_PUBLIC_URL` to its HTTPS origin and share that origin.
Render Free can sleep after 15 idle minutes, take about a minute to start again,
and suspend service when included usage is exhausted. Check both a warm and an
idle connection before sharing the URL. Render can roll back to a previous deploy.
[Blueprint documentation](https://render.com/docs/infrastructure-as-code) ·
[Free service limits](https://render.com/docs/free)

### Enable indexed search

Use an OpenSearch cluster reachable from Render. An external cluster should use
HTTPS and HTTP Basic authentication. If hosting the cluster on Render, use a
Private Service in Frankfurt with a persistent disk. The public MCP can remain
on its Free plan. The loopback address in the local Compose file is for local use.

1. Build the `tuik-resources` alias with `tuik-mcp-index --full` using the index
   writer's credentials. See [indexing](INDEXING.md) for incremental refreshes
   and [content indexing](CONTENT_INDEX.md) for PDF and table search.
2. In the existing Render service, open **Environment** and set
   `TUIK_OPENSEARCH_URL` to the cluster URL. For Basic auth, include the
   percent-encoded read-only credentials in the URL. Grant the public MCP user
   search access to the alias and the backing indexes. Set
   `TUIK_OPENSEARCH_INDEX` if using a different alias, or
   `TUIK_OPENSEARCH_TIMEOUT_SECONDS` to override the 5-second default. Render
   prompts for the URL when creating a Blueprint. Add it manually for an
   existing service.
3. Deploy and call `search_tuik` with `{"query":"tufe","limit":3}`. Verify
   `backend: opensearch`, `ranking: lexical`, and a matching TÜFE release.
   Also verify `search_tuik_datasets` returns `backend: opensearch`.

The public profile uses lexical ranking. An unset URL or an unavailable
cluster falls back to portal or literal search. Clear the URL and redeploy to
disable the index. The `/readyz` endpoint checks the MCP process.

## Connect and verify

- Claude → **Customize → Connectors → Add custom connector**. Enter the `/mcp`
  URL and select **No sign in** if asked. Claude Free allows one custom connector.
  [Claude connection guide](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)
- ChatGPT web → **Plugins → Add custom MCP server**. Enter the same URL and select
  **No authentication**. Custom connections depend on plan and workspace permissions.
  [ChatGPT connection guide](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)

In each client, search for `Altın Hariç Dış Ticaret Hadleri`, open a dataset in the
results and request its first three CSV rows with the official source link.
Repeat after the preview has idled. Record the client, result and published URL
in [#103](https://github.com/ByRock010/TUIK-Data-MCP-Server/issues/103).

For a [sector briefing](SECTOR_BRIEFINGS.md), select `sector_briefing` in the
client's prompt menu or request it through MCP `prompts/get`. Use the returned
arguments with `build_tuik_report`, then read `report.xlsx`, `report.pptx` and
`report.pdf` from each file's `url`, or through `resources/read`. If a live source changed,
use the retained replay described in the sector briefing guide.

## Published transport verification

On 8 December 2026, the Python and TypeScript MCP SDKs (both 1.30.0)
independently connected to [the deployed preview](https://tuik-mcp.onrender.com/mcp).
Each discovered the four tools then offered, found the pinned foreign-trade dataset, opened
its resource details, and read three CSV rows with the official TÜİK URL.
Both initialized without a transport session ID. The Python run took 27.01 s
and the following TypeScript run took 1.06 s. The worker's idle state was
unobserved. The interactive ChatGPT and Claude connector checks above remain
separate.

## Local check and limits

```sh
python -m pip install -e '.[hosted,dev]'
python -m pytest -q tests/test_public_http.py tests/test_hosted_mcp.py
TUIK_PUBLIC_URL=http://127.0.0.1:8000 PORT=8000 tuik-mcp-public
```

`GET /readyz` confirms that the process is serving locally. The MCP endpoint
checks the configured Host and permits a supplied Origin only from that service,
ChatGPT, or Claude. Native MCP clients may omit Origin. One worker owns the
shared TÜİK pacing, outage circuit, and in-memory admission counters. The
preview caps requests at 60/minute, 500/day, and 10,000/month. Search, resource
details, themes and classification search are light. Every other tool is heavy:
one heavy call runs at a time (HTTP 503 `busy` otherwise), with 150 heavy calls
and 40 saves (reports, refreshes, workbooks and calculations or charts with
`save=true`) per day. Quota exhaustion returns HTTP 429. A chart that exceeds the
inline response limit returns its summary with instructions for saving the image.
A heavy call may run for 90 seconds; every other request returns HTTP 504
`request_timeout` after 30 seconds. On a 0.1-CPU, 512 MiB container, a report
with PowerPoint, Word, PDF and XLSX took 42 seconds and used about 420 MiB.
HTTPS downloads and `resources/read` share one artifact download slot. Both
count against the shared request limits. Request and regular response bodies are
capped at 64 KiB and 128 KiB, artifact downloads at 12 MiB, and outbound files
at 8 MiB. Saved artifacts are capped at 128 MiB in
total and 16 MiB per bundle. Set `TUIK_PUBLIC_ARTIFACT_DIR` to keep them in a
chosen directory; otherwise the worker uses a temporary directory. Counters reset on worker restart. Check Render usage and logs before
expanding the audience.
