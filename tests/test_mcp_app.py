"""Exercise fallback tool results and MCP Apps metadata with the pinned SDK."""

import base64
import csv
import hashlib
import io
import json
import sys
from importlib.metadata import version
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tuik_mcp.app import UI_URI

pytestmark = pytest.mark.skipif(version("mcp") != "1.30.0", reason="App uses reviewed MCP SDK")


def parameters(tmp_path, enabled):
    return StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("mcp_app_server.py"))],
        env={"TUIK_ENABLE_MCP_APP": enabled, "TUIK_ARTIFACT_DIR": str(tmp_path)},
    )


async def test_app_is_opt_in(tmp_path):
    async with (
        stdio_client(parameters(tmp_path, "0")) as (read, write),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        assert "explore_tuik_labour" not in {
            item.name for item in (await client.list_tools()).tools
        }
        assert UI_URI not in {str(item.uri) for item in (await client.list_resources()).resources}


async def test_stdio_app_with_structured_text_and_exact_bundle(tmp_path):
    pytest.importorskip("matplotlib")
    async with (
        stdio_client(parameters(tmp_path, "1")) as (read, write),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        tool = next(
            item for item in (await client.list_tools()).tools if item.name == "explore_tuik_labour"
        )
        assert tool.meta["ui"]["resourceUri"] == UI_URI
        (view,) = (await client.read_resource(UI_URI)).contents
        assert view.mimeType == "text/html;profile=mcp-app"
        assert view.meta["ui"]["csp"] == {}
        digest = hashlib.sha256(view.text.split("<script>")[1].split("</script>")[0].encode())
        assert base64.b64encode(digest.digest()).decode() in view.text

        result = await client.call_tool("explore_tuik_labour", {"months": 3})
        assert not result.isError
        payload = result.structuredContent
        assert payload["status"] == "ok", payload
        assert len(payload["table"]["columns"]) == 4
        assert payload["table"]["rows"][0][0] == "2026-02"
        fallback = json.loads(next(item.text for item in result.content if item.type == "text"))
        assert fallback["table"] == payload["table"]
        assert fallback["selection_id"] == payload["selection_id"]

        filtered = await client.call_tool(
            "explore_tuik_labour", {"adjustment": "original", "group": "women", "months": 2}
        )
        data = filtered.structuredContent
        assert data.get("status") == "ok", data
        assert data["table"] == {
            "columns": ["Zaman", "Kadın"],
            "rows": [["2026-03", "10.3"], ["2026-04", "10.4"]],
        }
        assert data["selection_id"] != payload["selection_id"]
        assert data["snapshot_id"] == payload["snapshot_id"]
        links = {item.name: item.uri for item in filtered.content if item.type == "resource_link"}
        (plotted,) = (await client.read_resource(links["chart-data.csv"])).contents
        assert list(csv.reader(io.StringIO(plotted.text))) == [
            data["table"]["columns"],
            *data["table"]["rows"],
        ]
        (spec,) = (await client.read_resource(links["chart-spec.json"])).contents
        assert json.loads(spec.text)["series"][0]["values"] == [10.3, 10.4]
        (png,) = (await client.read_resource(links["chart.png"])).contents
        assert png.blob == next(item.data for item in filtered.content if item.type == "image")
        invalid = await client.call_tool("explore_tuik_labour", {"months": 37})
        assert invalid.isError
