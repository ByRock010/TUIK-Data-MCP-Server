"""Exercise anonymous Streamable HTTP using recorded public TÜİK responses."""

from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from tuik_mcp.http_transport import MAX_REQUEST
from tuik_mcp.public_http import PublicBoundary, create_public_app
from tuik_mcp.utils.rendering import rendered

ORIGIN = "https://public.example.test"
FLOW = "flow:DF_ALTINSIZ_DTH+V1.0"
FIXTURES = Path(__file__).with_name("fixtures")
ACCEPT = {"accept": "application/json, text/event-stream"}


async def test_public_sdk_discovery_and_bounded_csv():
    calls = []
    # A first-page preview must work when the complete CSV exceeds the cell scan cap.
    headers = b";".join(f"Column {index}".encode() for index in range(20))
    row = b";".join([b"test" * 8] * 20)
    csv = headers + b"\n" + (row + b"\n") * 6000

    def source(request):
        assert "authorization" not in request.headers
        calls.append(request.url.path)
        if request.url.path == "/api/tr/dataflows":
            return httpx.Response(200, content=(FIXTURES / "flows.json").read_bytes())
        assert request.url.path.endswith("/file/csv")
        return httpx.Response(
            200,
            content=csv,
            headers={"content-type": "text/csv"},
        )

    app = create_public_app(ORIGIN, upstream_transport=httpx.MockTransport(source))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), headers={"origin": "https://claude.ai"}
        ) as http,
        streamable_http_client(f"{ORIGIN}/mcp", http_client=http) as (read, write, session_id),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        assert session_id() is None
        tools = (await session.list_tools()).tools
        assert {tool.name for tool in tools} == {
            "search_tuik",
            "search_tuik_datasets",
            "get_tuik_resource",
            "get_tuik_data",
        }
        assert all(tool.annotations and tool.annotations.readOnlyHint is True for tool in tools)
        assert not (await session.list_resources()).resources
        assert not (await session.list_resource_templates()).resourceTemplates
        result = await session.call_tool("search_tuik_datasets", {"query": "Altın Hariç"})
        assert FLOW in {item["id"] for item in result.structuredContent["results"]}
        result = await session.call_tool("get_tuik_resource", {"resource_id": FLOW})
        assert result.structuredContent["id"] == FLOW
        result = await session.call_tool("get_tuik_data", {"resource_id": FLOW, "limit": 1})
        payload = result.structuredContent
        assert payload["status"] == "ok" and payload["format"] == "csv"
        assert payload["truncated"] and len(payload["rows"]) == 1
        assert payload["total_rows"] is None
        assert (
            payload["source_url"].endswith("/file/csv") and payload["download_links"][0]["verified"]
        )
        result = await session.call_tool("get_tuik_data", {"resource_id": FLOW, "limit": 50})
        payload = result.structuredContent
        assert payload["status"] == "ok" and payload["truncated"]
        assert 0 < len(payload["rows"]) < 50 and len(rendered(payload)) <= 32 * 1024
        warning = payload["warnings"][-1]
        assert "output budget" in warning and "official CSV link in download_links" in warning
        assert "query" not in warning
        assert (await session.call_tool("get_tuik_data", {"resource_id": "press:123"})).isError
        assert (
            await session.call_tool("get_tuik_data", {"resource_id": FLOW, "limit": 51})
        ).isError
    assert len(calls) == 2


async def test_public_wire_boundary_and_quota(monkeypatch):
    app = create_public_app(ORIGIN)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN) as http,
    ):
        health = await http.get("/readyz")
        assert health.json() == {"status": "ok"}
        assert (await http.get("/mcp")).status_code == 405
        assert (await http.post("/mcp", headers={"host": "bad.invalid"})).status_code == 403
        assert (
            await http.post("/mcp", headers={"origin": "https://bad.invalid"})
        ).status_code == 403
        assert (await http.post("/mcp", content=b"x" * (MAX_REQUEST + 1))).status_code == 413
        assert (await http.post("/mcp", content=b"{")).status_code == 400
        monkeypatch.setattr(PublicBoundary, "admit", lambda self, now: False)
        rejected = await http.post("/mcp", headers=ACCEPT, json={"method": "tools/list"})
        assert rejected.status_code == 429 and rejected.json() == {"error": "request_limit"}
        assert rejected.headers["cache-control"] == "private, no-store"
        assert (await http.get("/readyz")).status_code == 200
