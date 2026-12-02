"""Recorded-source server for protocol and reference-host checks of the optional App."""

import json
import sys

import httpx
from test_observations import FIXTURES, labour

from tuik_mcp import server
from tuik_mcp.app import FLOW, GROUP_LABELS, register
from tuik_mcp.clients.base import HttpClient

DATA = labour(
    *(
        {
            "İşgücü Göstergeleri": "İşsizlik Oranı (%)",
            "Mevsimsel Düzeltme": adjustment,
            "Cinsiyet": group,
            "Zaman": f"2026-0{month}",
            "Gözlem Değeri": f"{base + index},{month}",
        }
        for adjustment, base in (("Mevsim etkilerinden arındırılmış", 8), ("Arındırılmamış", 9))
        for index, group in enumerate(GROUP_LABELS.values())
        for month in range(1, 5)
    )
)


def source(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/api/tr/dataflows":
        (flow,) = json.loads((FIXTURES / "flows.json").read_bytes())
        return httpx.Response(
            200, json=[flow | {"id": FLOW.removeprefix("flow:"), "name": "İşgücü Göstergeleri"}]
        )
    if request.url.path.endswith("/file/csv"):
        return httpx.Response(200, content=DATA, headers={"content-type": "text/csv"})
    raise AssertionError(f"Unexpected fixture request: {request.url}")


def client(settings):
    return HttpClient(settings, httpx.MockTransport(source))


if __name__ == "__main__":
    server.HttpClient = client
    if sys.argv[1:] == ["--http"]:
        import uvicorn
        from starlette.middleware.cors import CORSMiddleware

        register(server.mcp)
        server.mcp.settings.stateless_http = True
        server.mcp.settings.json_response = True
        app = CORSMiddleware(
            server.mcp.streamable_http_app(),
            allow_origins=["http://localhost:8080"],
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Content-Type", "MCP-Protocol-Version", "MCP-Session-Id"],
            expose_headers=["MCP-Protocol-Version", "MCP-Session-Id"],
        )
        uvicorn.run(app, host="127.0.0.1", port=3001)
    else:
        server.main()
