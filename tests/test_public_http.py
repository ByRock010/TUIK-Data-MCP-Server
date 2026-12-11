"""Exercise anonymous Streamable HTTP using recorded public TÜİK responses."""

import asyncio
import base64
import importlib.util
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from tuik_mcp import public_http, server
from tuik_mcp.http_transport import MAX_REQUEST
from tuik_mcp.public_http import PUBLIC_TOOLS, SAVE_TOOLS, PublicBoundary, create_public_app

ORIGIN = "https://public.example.test"
FLOW = "flow:DF_ALTINSIZ_DTH+V1.0"
FIXTURES = Path(__file__).with_name("fixtures")
ACCEPT = {"accept": "application/json, text/event-stream"}


async def test_public_sdk_serves_every_tool_and_shared_artifacts(tmp_path):
    calls = []

    def source(request):
        assert "authorization" not in request.headers
        calls.append(request.url.path)
        if request.url.path == "/api/tr/dataflows":
            return httpx.Response(200, content=(FIXTURES / "flows.json").read_bytes())
        assert request.url.path.endswith("/file/csv")
        return httpx.Response(
            200,
            content=(FIXTURES / "data.csv").read_bytes(),
            headers={"content-type": "text/csv"},
        )

    app = create_public_app(
        ORIGIN, upstream_transport=httpx.MockTransport(source), artifact_dir=tmp_path / "art"
    )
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
        tools = {tool.name: tool for tool in (await session.list_tools()).tools}
        assert set(tools) == {tool.__name__ for tool in PUBLIC_TOOLS}
        assert len(tools) == 15
        assert set(tools) == set(server.mcp._tool_manager._tools)
        writers = {name for name, tool in tools.items() if not tool.annotations.readOnlyHint}
        assert writers == SAVE_TOOLS | {"chart_tuik_data"}
        (template,) = (await session.list_resource_templates()).resourceTemplates
        assert template.uriTemplate == "tuik-artifact://{artifact_id}/{name}"
        result = await session.call_tool("search_tuik_datasets", {"query": "Altın Hariç"})
        assert FLOW in {item["id"] for item in result.structuredContent["results"]}
        result = await session.call_tool("get_tuik_data", {"resource_id": FLOW, "limit": 1})
        first = result.structuredContent
        assert first["status"] == "ok" and len(first["rows"]) == 1 and first["next_cursor"]
        resume = {"resource_id": FLOW, "cursor": first["next_cursor"], "limit": 1}
        result = await session.call_tool("get_tuik_data", resume)
        assert result.structuredContent["rows"] != first["rows"]
        if importlib.util.find_spec("matplotlib") is None:
            return
        chart = {
            "resource_id": FLOW,
            "x": ["Zaman (2015-01)"],
            "y": ["Gözlem Değeri"],
            "decimal_separator": ",",
            "save": True,
        }
        result = await session.call_tool("chart_tuik_data", chart)
        payload = result.structuredContent
        assert payload["status"] == "ok", result
        assert all(item.type != "image" for item in result.content)
        (png,) = [item for item in payload["artifact"]["files"] if item["mime_type"] == "image/png"]
        (content,) = (await session.read_resource(png["uri"])).contents
        assert base64.b64decode(content.blob).startswith(b"\x89PNG\r\n")
        assert any((tmp_path / "art").iterdir())
    assert sum(path.endswith("/file/csv") for path in calls) == 1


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


def tool_call(name, arguments):
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }


async def test_public_heavy_calls_are_serialized_and_capped(tmp_path, monkeypatch):
    started, release = asyncio.Event(), asyncio.Event()

    async def source(request):
        if request.url.path == "/api/tr/dataflows":
            return httpx.Response(200, content=(FIXTURES / "flows.json").read_bytes())
        started.set()
        await release.wait()
        return httpx.Response(404)

    app = create_public_app(
        ORIGIN, upstream_transport=httpx.MockTransport(source), artifact_dir=tmp_path
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=ACCEPT
        ) as http,
    ):
        read = tool_call("get_tuik_data", {"resource_id": FLOW, "limit": 1})
        first = asyncio.create_task(http.post("/mcp", json=read))
        await started.wait()
        busy = await http.post("/mcp", json=tool_call("inspect_tuik_data", {"resource_id": FLOW}))
        assert busy.status_code == 503 and busy.json() == {"error": "busy"}
        light = await http.post("/mcp", json=tool_call("search_tuik_datasets", {"query": "Altın"}))
        assert light.status_code == 200
        release.set()
        assert (await first).status_code == 200

        monkeypatch.setattr(public_http, "SAVES_PER_DAY", 0)
        chart = {"resource_id": FLOW, "x": ["a"], "y": ["b"], "save": True}
        saved = await http.post("/mcp", json=tool_call("chart_tuik_data", chart))
        assert saved.status_code == 429 and saved.json() == {"error": "save_limit"}
        report = await http.post("/mcp", json=tool_call("export_tuik_workbook", {}))
        assert report.json() == {"error": "save_limit"}
        monkeypatch.setattr(public_http, "HEAVY_PER_DAY", 0)
        capped = await http.post("/mcp", json=tool_call("query_tuik_dimensions", {}))
        assert capped.status_code == 429 and capped.json() == {"error": "heavy_limit"}
