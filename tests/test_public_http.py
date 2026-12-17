"""Exercise anonymous Streamable HTTP using recorded public TÜİK responses."""

import asyncio
import base64
import hashlib
import importlib.util
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from tuik_mcp import http_transport, public_http, server
from tuik_mcp.artifacts import ArtifactError, ArtifactInput, ArtifactStore, PendingFile
from tuik_mcp.config import Settings
from tuik_mcp.http_transport import MAX_REQUEST, MAX_RESPONSE
from tuik_mcp.models.chart import ChartResponse
from tuik_mcp.public_http import PUBLIC_TOOLS, PublicBoundary, create_public_app
from tuik_mcp.search.indexer import OpenSearchStore
from tuik_mcp.services import catalog
from tuik_mcp.services.catalog import CatalogService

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
        # Only the key-based SDMX tool stays local: a shared server must not lend
        # one user's TÜİK API key to every caller.
        assert set(tools) == set(server.mcp._tool_manager._tools) - {"query_tuik_sdmx"}
        writers = {name for name, tool in tools.items() if not tool.annotations.readOnlyHint}
        assert writers == {
            "build_tuik_report",
            "calculate_tuik_series",
            "chart_tuik_data",
            "export_tuik_workbook",
            "refresh_tuik_report",
        }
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


async def test_public_uses_configured_opensearch_and_falls_back(monkeypatch):
    monkeypatch.setenv("TUIK_OPENSEARCH_URL", "https://reader:p%40ss@search.example.test")
    monkeypatch.setenv("TUIK_OPENSEARCH_INDEX", "public-tuik")
    monkeypatch.setenv("TUIK_OPENSEARCH_TIMEOUT_SECONDS", "2")
    monkeypatch.setenv("TUIK_SEMANTIC_SEARCH", "true")
    cluster_responses = iter(
        [
            httpx.Response(200, json={"hits": {"total": {"value": 0}, "hits": []}}),
            httpx.Response(503, text="private error details"),
        ]
    )

    def cluster(request):
        assert request.url.host == "search.example.test"
        assert request.url.path == "/public-tuik/_search"
        credentials = base64.b64encode(b"reader:p@ss").decode()
        assert request.headers["authorization"] == f"Basic {credentials}"
        assert request.extensions["timeout"]["read"] == 2
        return next(cluster_responses)

    def portal(request):
        assert request.url.path == "/api/tr/dataflows"
        assert "authorization" not in request.headers
        return httpx.Response(200, content=(FIXTURES / "flows.json").read_bytes())

    monkeypatch.setattr(
        catalog, "OpenSearchStore", partial(OpenSearchStore, transport=httpx.MockTransport(cluster))
    )
    app = create_public_app(ORIGIN, upstream_transport=httpx.MockTransport(portal))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=ACCEPT
        ) as http,
    ):
        query = tool_call("search_tuik_datasets", {"query": "Altın Hariç"})
        response = await http.post("/mcp", json=query)
        result = response.json()["result"]["structuredContent"]
        assert result["backend"] == "opensearch" and result["ranking"] == "lexical"

        response = await http.post("/mcp", json=query)
        result = response.json()["result"]["structuredContent"]
        assert result["backend"] == "literal"
        assert FLOW in {item["id"] for item in result["results"]}
        assert any("HTTP 503" in warning for warning in result["warnings"])
        assert "private error details" not in response.text


async def test_public_can_page_through_a_snapshot_over_four_mib(tmp_path):
    headers = ";".join(f"Column {index}" for index in range(20))
    cells = ";".join(["test" * 8] * 19)
    rows = (f"{index:032d};{cells}" for index in range(6000))
    csv = ("\n".join([headers, *rows]) + "\n").encode()

    def source(request):
        if request.url.path == "/api/tr/dataflows":
            return httpx.Response(200, content=(FIXTURES / "flows.json").read_bytes())
        assert request.url.path.endswith("/file/csv")
        return httpx.Response(200, content=csv, headers={"content-type": "text/csv"})

    app = create_public_app(
        ORIGIN, upstream_transport=httpx.MockTransport(source), artifact_dir=tmp_path
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=ACCEPT
        ) as http,
    ):
        arguments = {"resource_id": FLOW, "limit": 1}
        for index in range(2):
            result = await http.post("/mcp", json=tool_call("get_tuik_data", arguments))
            assert result.status_code == 200
            page = result.json()["result"]["structuredContent"]
            assert page["status"] == "ok", page
            assert page["total_rows"] == 6000 and page["next_cursor"]
            (row,) = page["rows"]
            assert row["Column 0"] == f"{index:032d}"
            arguments["cursor"] = page["next_cursor"]


async def test_public_chart_keeps_its_summary_when_the_image_exceeds_the_limit(
    tmp_path, monkeypatch
):
    image = b"small image"

    async def render_chart(self, resource_id, *args, **kwargs):
        return ChartResponse(
            resource_id=resource_id,
            source_url=ORIGIN,
            status="ok",
            image="image/png",
            x_points=10,
            warnings=["Original warning"],
        ), image

    monkeypatch.setattr(CatalogService, "chart", render_chart)
    app = create_public_app(ORIGIN, artifact_dir=tmp_path)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=ACCEPT
        ) as http,
    ):
        request = tool_call("chart_tuik_data", {"resource_id": FLOW, "x": ["a"], "y": ["b"]})
        small = await http.post("/mcp", json=request)
        assert small.status_code == 200
        assert small.json()["result"]["content"][0]["type"] == "image"

        # The PNG fits as raw bytes; base64 and the RPC response make it too large.
        image = b"x" * (MAX_RESPONSE * 3 // 4)
        large = await http.post("/mcp", json=request)
        assert large.status_code == 200
        result = large.json()["result"]
        assert [item["type"] for item in result["content"]] == ["text"]
        summary = result["structuredContent"]
        assert (summary["status"], summary["x_points"]) == ("ok", 10)
        assert summary["image"] is None and summary["artifact"] is None
        assert summary["warnings"][0] == "Original warning"
        assert "save=true" in summary["warnings"][1]
        assert "save=true" in result["content"][0]["text"]
    assert not list(tmp_path.iterdir())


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
        calculation = {"resource_id": FLOW, "operation": "extrema"}
        saved_calculation = await http.post(
            "/mcp", json=tool_call("calculate_tuik_series", {**calculation, "save": True})
        )
        assert saved_calculation.status_code == 429
        assert saved_calculation.json() == {"error": "save_limit"}
        unsaved_calculation = await http.post(
            "/mcp", json=tool_call("calculate_tuik_series", {**calculation, "save": False})
        )
        assert unsaved_calculation.status_code == 200
        monkeypatch.setattr(public_http, "HEAVY_PER_DAY", 0)
        capped = await http.post("/mcp", json=tool_call("query_tuik_dimensions", {}))
        assert capped.status_code == 429 and capped.json() == {"error": "heavy_limit"}


def slow_source(delay):
    async def source(request):
        if request.url.path == "/api/tr/dataflows":
            await asyncio.sleep(delay["dataflows"])
            return httpx.Response(200, content=(FIXTURES / "flows.json").read_bytes())
        await asyncio.sleep(delay["csv"])
        return httpx.Response(
            200,
            content=(FIXTURES / "data.csv").read_bytes(),
            headers={"content-type": "text/csv"},
        )

    return httpx.MockTransport(source)


async def test_heavy_calls_get_a_longer_deadline_than_light_calls(tmp_path, monkeypatch):
    # Report and PDF rendering outlast the transport default on a small shared CPU.
    monkeypatch.setattr(http_transport, "DEADLINE", 0.5)
    monkeypatch.setattr(public_http, "HEAVY_DEADLINE", 3)
    delay = {"dataflows": 1.0, "csv": 0.0}
    app = create_public_app(ORIGIN, upstream_transport=slow_source(delay), artifact_dir=tmp_path)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=ACCEPT
        ) as http,
    ):
        light = await http.post("/mcp", json=tool_call("get_tuik_resource", {"resource_id": FLOW}))
        assert light.status_code == 504 and light.json() == {"error": "request_timeout"}

        # Past the light deadline but within the heavy one.
        delay.update(dataflows=0.0, csv=1.0)
        read = tool_call("get_tuik_data", {"resource_id": FLOW, "limit": 1})
        heavy = await http.post("/mcp", json=read)
        assert heavy.status_code == 200
        assert heavy.json()["result"]["structuredContent"]["status"] == "ok"


async def test_heavy_calls_still_stop_at_their_deadline(tmp_path, monkeypatch):
    monkeypatch.setattr(http_transport, "DEADLINE", 0.5)
    monkeypatch.setattr(public_http, "HEAVY_DEADLINE", 1)
    delay = {"dataflows": 0.0, "csv": 3.0}
    app = create_public_app(ORIGIN, upstream_transport=slow_source(delay), artifact_dir=tmp_path)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=ACCEPT
        ) as http,
    ):
        read = tool_call("get_tuik_data", {"resource_id": FLOW, "limit": 1})
        slow = await http.post("/mcp", json=read)
        assert slow.status_code == 504 and slow.json() == {"error": "request_timeout"}
        # The timed-out call released its heavy slot.
        other = await http.post("/mcp", json=tool_call("inspect_tuik_data", {"resource_id": FLOW}))
        assert other.status_code != 503


async def test_public_saves_get_https_download_links(tmp_path, monkeypatch):
    root = tmp_path / "art"
    app = create_public_app(ORIGIN, artifact_dir=root)
    source = b"Zaman;Gozlem\n2026-01;1,5\n"
    writer = ArtifactStore(Settings(), root=root, link_base=ORIGIN)
    manifest = await writer.create(
        kind="chart",
        title="t",
        citation="TÜİK",
        inputs=[
            ArtifactInput(
                resource_id=FLOW,
                source_url="https://databrowser2.tuik.gov.tr/#/tr/tuik/TR,DF_X,1.0",
                file_url="https://veriportali.tuik.gov.tr/api/tr/dataflows/DF_X/file/csv",
                format="csv",
                retrieved_at=datetime.now(UTC),
                sha256=hashlib.sha256(source).hexdigest(),
                size=len(source),
            )
        ],
        files=[
            PendingFile(
                name="report.pdf",
                role="output",
                mime_type="application/pdf",
                content=b"%PDF-1.7 test",
            )
        ],
    )
    summary = writer.summary(manifest)
    (pdf,) = summary.files
    artifact_id = manifest.artifact_id
    assert pdf.url == f"{ORIGIN}/artifacts/{artifact_id}/report.pdf"
    assert summary.manifest_url == f"{ORIGIN}/artifacts/{artifact_id}/manifest.json"
    assert "url" in summary.retrieval and "tuik-mcp-artifacts" not in summary.retrieval
    assert ArtifactStore(Settings(), root=root).summary(manifest).files[0].url is None

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN) as http,
    ):
        got = await http.get(f"/artifacts/{artifact_id}/report.pdf")
        assert got.status_code == 200 and got.content == b"%PDF-1.7 test"
        assert got.headers["content-type"] == "application/pdf"
        assert got.headers["content-disposition"] == 'attachment; filename="report.pdf"'
        assert got.headers["x-content-type-options"] == "nosniff"
        assert got.headers["cache-control"] == "private, no-store"
        listed = await http.get(f"/artifacts/{artifact_id}/manifest.json")
        assert listed.json()["artifact_id"] == artifact_id

        pdf_path = f"/artifacts/{artifact_id}/report.pdf"
        read_request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "resources/read",
            "params": {"uri": pdf.uri},
        }
        sending = asyncio.Event()
        resume = asyncio.Event()

        async def hold_body(scope, receive, send):
            async def send_when_ready(message):
                if message["type"] == "http.response.body":
                    sending.set()
                    await resume.wait()
                await send(message)

            await app(scope, receive, send_when_ready)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=hold_body), base_url=ORIGIN
        ) as held_http:
            async with asyncio.TaskGroup() as tasks:
                held = tasks.create_task(held_http.get(pdf_path))
                try:
                    await asyncio.wait_for(sending.wait(), timeout=5)
                    for other in (
                        await http.get(pdf_path),
                        await http.post("/mcp", headers=ACCEPT, json=read_request),
                    ):
                        assert other.status_code == 503
                        assert other.json() == {"error": "busy"}
                finally:
                    resume.set()
            assert held.result().status_code == 200
        read = await http.post("/mcp", headers=ACCEPT, json=read_request)
        assert read.status_code == 200 and "result" in read.json()

        missing = "art_" + "0" * 32
        for path in (
            f"/artifacts/{missing}/report.pdf",
            f"/artifacts/{artifact_id}/other.pdf",
            f"/artifacts/{artifact_id}/..%2Fx",
        ):
            assert (await http.get(path)).status_code == 404, path
        assert (await http.get("/artifacts/art_x/report.pdf")).status_code == 404
        posted = await http.post(f"/artifacts/{artifact_id}/report.pdf")
        assert posted.status_code == 405
        wrong_host = await http.get(
            f"/artifacts/{artifact_id}/report.pdf", headers={"host": "bad.invalid"}
        )
        assert wrong_host.status_code == 403

        monkeypatch.setattr(
            ArtifactStore,
            "manifest",
            lambda self, _id: (_ for _ in ()).throw(ArtifactError("expired", "x")),
        )
        assert (await http.get(f"/artifacts/{artifact_id}/report.pdf")).status_code == 410
        monkeypatch.setattr(PublicBoundary, "admit", lambda self, now: False)
        assert (await http.get(f"/artifacts/{artifact_id}/report.pdf")).status_code == 429
