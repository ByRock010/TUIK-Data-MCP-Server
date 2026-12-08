# Public TÜİK MCP preview

The `tuik-mcp-public` entry point serves Streamable HTTP at `/mcp`. It exposes
TÜİK portal and dataset search, resource details, and up to 50 rows from an
official CSV export. Each data result includes its source URL. A sampled CSV
with more rows sets `truncated` and leaves the total row count unset. The preview
serves data without asking users to sign in.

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

## Published transport verification

On 8 December 2026, the Python and TypeScript MCP SDKs (both 1.30.0)
independently connected to [the deployed preview](https://tuik-mcp.onrender.com/mcp).
Each discovered all four tools, found the pinned foreign-trade dataset, opened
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
preview caps requests at 60/minute, 500/day, and 10,000/month, with one active
CSV read and 40 CSV calls per day. Quota exhaustion returns HTTP 429. Request and
regular response bodies are capped at 64 KiB and 128 KiB, and outbound files at
8 MiB. Counters reset on worker restart. Check Render usage and logs before
expanding the audience.
