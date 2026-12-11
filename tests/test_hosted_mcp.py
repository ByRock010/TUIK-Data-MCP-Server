"""Exercise the hosted entry point against recorded sources and fake introspection."""

import asyncio
import base64
import json
import sqlite3
import sys
import threading
import time
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from mcp import ClientSession, McpError
from mcp.client.streamable_http import streamable_http_client

from tuik_mcp import http_transport
from tuik_mcp.hosted import METADATA, create_hosted_app
from tuik_mcp.hosted_auth import READ, REPORTS, HostedSettings
from tuik_mcp.http_transport import MAX_REQUEST
from tuik_mcp.services import files

FIXTURES = Path(__file__).with_name("fixtures")
ORIGIN = "https://pilot.example.test"
RESOURCE = f"{ORIGIN}/mcp"
ISSUER = "https://identity.example.test"
FLOW = "flow:DF_ALTINSIZ_DTH+V1.0"
ACCEPT = {"accept": "application/json, text/event-stream"}
QUERY = {"resource_id": FLOW, "query": {"columns": ["Gözlem Değeri"]}, "limit": 1}
INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-11-25",
        "capabilities": {},
        "clientInfo": {"name": "fixture-client", "version": "1"},
    },
}


def configuration(tmp_path, **overrides):
    values = {
        "resource_url": RESOURCE,
        "issuer_url": ISSUER,
        "introspection_url": f"{ISSUER}/introspect",
        "introspection_client_id": "server-client",
        "introspection_secret": "fixture-secret",
        "subjects": {"alice", "bob", "reader"},
        "client_ids": {"fixture-client"},
        "artifact_dir": tmp_path / "private",
    }
    return HostedSettings(**(values | overrides))


def headers(token):
    return {"authorization": f"Bearer {token}"}


@asynccontextmanager
async def app_client(
    tmp_path,
    *,
    blocking_upstream=None,
    blocking_issuer=None,
    source_starts=None,
    source_response=None,
    **overrides,
):
    introspections = []
    upstream = []
    config = configuration(tmp_path, **overrides)

    async def issuer(request):
        assert request.url == f"{ISSUER}/introspect"
        assert (
            request.headers["authorization"]
            == httpx.BasicAuth("server-client", "fixture-secret")._auth_header
        )
        token = parse_qs(request.content.decode())["token"][0]
        introspections.append(token)
        if blocking_issuer:
            await blocking_issuer()
        if token == "issuer-unavailable":
            return httpx.Response(302, headers={"location": "https://untrusted.example.test"})
        claims = {
            "active": True,
            "iss": ISSUER,
            "exp": int(time.time()) + 60,
            "sub": "alice",
            "client_id": "fixture-client",
            "aud": RESOURCE,
            "scope": f"{READ} {REPORTS}",
        }
        changes = {subject: {"sub": subject} for subject in config.subjects} | {
            "reader": {"sub": "reader", "scope": READ},
            "no-scope": {"scope": "other"},
            "expired": {"exp": 1},
            "wrong-issuer": {"iss": ORIGIN},
            "wrong-aud": {"aud": f"{ORIGIN}/different"},
            "wrong-client": {"client_id": "unregistered"},
            "uninvited": {"sub": "uninvited"},
        }
        body = claims | changes[token] if token in changes else {"active": False}
        return httpx.Response(200, stream=httpx.ByteStream(json.dumps(body).encode()))

    async def source(request):
        assert "authorization" not in request.headers
        upstream.append(request.url.path)
        if source_starts is not None:
            source_starts.append((request.url.path, time.monotonic()))
        if source_response is not None:
            response = source_response(request)
            if response is not None:
                return response
        if request.url.path == "/api/tr/dataflows":
            if blocking_upstream:
                await blocking_upstream()
            return httpx.Response(200, content=(FIXTURES / "flows.json").read_bytes())
        if request.url.path.endswith("/file/csv"):
            return httpx.Response(
                200,
                content=(FIXTURES / "data.csv").read_bytes(),
                headers={"content-type": "text/csv"},
            )
        raise AssertionError("Unexpected upstream call")

    app = create_hosted_app(
        config,
        issuer_transport=httpx.MockTransport(issuer),
        upstream_transport=httpx.MockTransport(source),
    )
    async with app.router.lifespan_context(app):
        yield httpx.ASGITransport(app=app), introspections, upstream


async def test_origin_auth_scope_and_wire_limits(tmp_path):
    async with (
        app_client(tmp_path) as (transport, introspections, upstream),
        httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers=ACCEPT) as client,
    ):
        bad_origin = await client.post(
            "/mcp", json=INIT, headers=headers("alice") | {"origin": ISSUER}
        )
        bad_host = await client.post(
            "/mcp", json=INIT, headers=headers("alice") | {"host": "untrusted.example.test"}
        )
        assert bad_origin.status_code == bad_host.status_code == 403
        assert introspections == []

        missing = await client.post("/mcp", json=INIT)
        assert missing.status_code == 401
        assert f"{ORIGIN}{METADATA}" in missing.headers["www-authenticate"]
        assert missing.headers["cache-control"] == "private, no-store"
        assert (await client.get(METADATA)).json() == {
            "resource": RESOURCE,
            "authorization_servers": [ISSUER],
            "scopes_supported": [READ, REPORTS],
            "bearer_methods_supported": ["header"],
        }
        assert (await client.get("/readyz")).json() == {"status": "ok"}

        for token in (
            "expired",
            "wrong-issuer",
            "wrong-aud",
            "wrong-client",
            "uninvited",
            "unknown",
        ):
            assert (await client.post("/mcp", json=INIT, headers=headers(token))).status_code == 401
        assert (
            await client.post("/mcp", json=INIT, headers=headers("issuer-unavailable"))
        ).status_code == 503
        assert (
            await client.post("/mcp", json=INIT, headers=headers("no-scope"))
        ).status_code == 403

        for method, params in (
            ("resources/read", {"uri": "tuik-artifact://art_invalid/a.png"}),
            ("tools/call", {"name": "chart_tuik_data", "arguments": {"save": "yes"}}),
        ):
            denied = await client.post(
                "/mcp",
                json={"jsonrpc": "2.0", "id": 2, "method": method, "params": params},
                headers=headers("reader"),
            )
            assert denied.status_code == 403
            assert f'scope="{READ} {REPORTS}"' in denied.headers["www-authenticate"]
        big = await client.post(
            "/mcp",
            content=b"x" * (MAX_REQUEST + 1),
            headers=headers("alice") | {"content-type": "application/json"},
        )
        assert big.status_code == 413
        response = await client.post("/mcp", json=INIT, headers=headers("alice"))
        assert response.status_code == 200
        assert "mcp-session-id" not in response.headers
        assert upstream == []
        assert (await client.get("/mcp", headers=headers("alice"))).status_code == 405


@asynccontextmanager
async def session(transport, subject):
    async with (
        httpx.AsyncClient(transport=transport, headers=headers(subject)) as http,
        streamable_http_client(RESOURCE, http_client=http) as (read, write, session_id),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        assert session_id() is None
        yield client


async def test_source_cooldown_is_shared_and_preserves_cached_metadata(tmp_path):
    path = "/api/tr/press/57987"

    def source(request):
        if request.url.path == path:
            return httpx.Response(503)
        return None

    async with (
        app_client(tmp_path, source_response=source) as (transport, _, upstream),
        session(transport, "alice") as alice,
        session(transport, "bob") as bob,
    ):
        cached = await alice.call_tool("get_tuik_resource", {"resource_id": FLOW})
        assert cached.structuredContent["id"] == FLOW
        cold = {"resource_id": "press:57987"}
        failure = await alice.call_tool("get_tuik_resource", cold)
        assert failure.structuredContent["code"] == "upstream_unavailable"
        blocked = await bob.call_tool("get_tuik_resource", cold)
        assert blocked.structuredContent["code"] == "upstream_circuit_open"
        reused = await bob.call_tool("get_tuik_resource", {"resource_id": FLOW})
        assert reused.structuredContent == cached.structuredContent
        assert upstream == ["/api/tr/dataflows"] + [path] * 3


async def test_two_identities_share_source_and_keep_owned_data_across_restart(
    tmp_path, monkeypatch
):
    clock = datetime(2026, 12, 9, tzinfo=UTC)

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.astimezone(tz)

    monkeypatch.setattr("tuik_mcp.hosted_limits.datetime", FixedDateTime)
    pytest.importorskip("matplotlib")
    args = {
        "resource_id": FLOW,
        "x": ["Zaman (2015-01)"],
        "y": ["Gözlem Değeri"],
        "decimal_separator": ",",
        "save": True,
    }
    async with app_client(tmp_path) as (transport, _, upstream), AsyncExitStack() as stack:
        alice = await stack.enter_async_context(session(transport, "alice"))
        bob = await stack.enter_async_context(session(transport, "bob"))
        tools = {tool.name for tool in (await alice.list_tools()).tools}
        assert "get_tuik_data" in tools
        assert "read_tuik_document" not in tools
        first, second = await asyncio.gather(
            alice.call_tool("get_tuik_data", QUERY),
            bob.call_tool("get_tuik_data", QUERY),
        )
        first, second = first.structuredContent, second.structuredContent
        assert first["rows"] == second["rows"] == [{"Gözlem Değeri": "98,4622068329301"}]
        assert first["next_cursor"] != second["next_cursor"]
        resume = {"resource_id": FLOW, "cursor": first["next_cursor"], "limit": 1}
        assert (await bob.call_tool("get_tuik_data", resume)).structuredContent["code"] == (
            "invalid_cursor"
        )
        assert (await alice.call_tool("get_tuik_data", resume)).structuredContent["rows"] == [
            {"Gözlem Değeri": "101,664854746884"}
        ]
        chart_result = await alice.call_tool("chart_tuik_data", args)
        chart = chart_result.structuredContent
        assert chart and chart["status"] == "ok", chart_result
        assert all(item.type != "image" for item in chart_result.content)
        artifact = chart["artifact"]
        (png,) = [item for item in artifact["files"] if item["mime_type"] == "image/png"]
        (content,) = (await alice.read_resource(png["uri"])).contents
        assert base64.b64decode(content.blob).startswith(b"\x89PNG\r\n")
        with pytest.raises(McpError, match="not_found"):
            await bob.read_resource(png["uri"])
        assert upstream.count("/api/tr/dataflows") == 1
        assert sum(path.endswith("/file/csv") for path in upstream) == 1

    clock += timedelta(minutes=1)
    async with (
        app_client(tmp_path) as (transport, _, upstream),
        session(transport, "alice") as alice,
    ):
        assert (await alice.call_tool("get_tuik_data", resume)).structuredContent["code"] == (
            "invalid_cursor"
        )
        (restored,) = (await alice.read_resource(png["uri"])).contents
        assert restored.blob == content.blob
        assert upstream == []


async def test_rate_and_active_call_admission(tmp_path):
    started, release = asyncio.Event(), asyncio.Event()

    async def blocked():
        started.set()
        await release.wait()

    async with (
        app_client(tmp_path, blocking_upstream=blocked) as (transport, _, _),
        httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers=ACCEPT) as client,
        session(transport, "alice") as alice,
    ):
        first = asyncio.create_task(alice.call_tool("get_tuik_data", QUERY))
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
            busy = await alice.call_tool("get_tuik_data", QUERY)
            assert busy.isError and "pilot_busy" in busy.content[0].text
        finally:
            release.set()
            assert (await first).structuredContent["rows"]

        without_query = {key: value for key, value in QUERY.items() if key != "query"}
        assert (await alice.call_tool("get_tuik_data", without_query)).structuredContent[
            "next_cursor"
        ]
        parse_limit = await alice.call_tool("get_tuik_data", QUERY)
        assert parse_limit.isError and "parse_limit" in parse_limit.content[0].text

        statuses = [
            (await client.post("/mcp", json=INIT, headers=headers("bob"))).status_code
            for _ in range(11)
        ]
        assert statuses == [200] * 10 + [429]


async def test_failed_credentials_do_not_spend_authenticated_quota(tmp_path, monkeypatch):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 26, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr("tuik_mcp.hosted_limits.datetime", FixedDateTime)
    monkeypatch.setattr("tuik_mcp.hosted_limits.monotonic", lambda: 120)
    subjects = {"alice", "bob", "reader", "deniz", "ece", "mert", "zeynep"}
    async with (
        app_client(tmp_path, subjects=subjects) as (transport, introspections, _),
        httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers=ACCEPT) as client,
    ):
        for _ in range(29):
            assert (await client.post("/mcp", json=INIT)).status_code == 401
        assert introspections == []
        assert (await client.post("/mcp", json=INIT, headers=headers("unknown"))).status_code == 401
        assert (await client.post("/mcp", json=INIT)).status_code == 429
        assert (await client.post("/mcp", json=INIT, headers=headers("expired"))).status_code == 429

        for subject in sorted(subjects - {"zeynep"}):
            for _ in range(10):
                response = await client.post("/mcp", json=INIT, headers=headers(subject))
                assert response.status_code == 200
        excess = await client.post("/mcp", json=INIT, headers=headers("zeynep"))
        assert excess.status_code == 429
        assert excess.headers["retry-after"] == "60"


async def test_request_and_parse_quotas_survive_worker_restart(tmp_path, monkeypatch):
    clock = datetime(2026, 12, 9, tzinfo=UTC)

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.astimezone(tz)

    monkeypatch.setattr("tuik_mcp.hosted_limits.datetime", FixedDateTime)
    async with (
        app_client(tmp_path) as (transport, _, _),
        httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers=ACCEPT) as client,
    ):
        for _ in range(2):
            reply = await client.post(
                "/mcp", json=tool_call("get_tuik_data", QUERY), headers=headers("alice")
            )
            assert reply.json()["result"]["structuredContent"]["rows"]
        for _ in range(8):
            assert (
                await client.post("/mcp", json=INIT, headers=headers("alice"))
            ).status_code == 200

    async with (
        app_client(tmp_path) as (transport, _, upstream),
        httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers=ACCEPT) as client,
    ):
        assert (await client.post("/mcp", json=INIT, headers=headers("alice"))).status_code == 429
        assert (await client.post("/mcp", json=INIT, headers=headers("bob"))).status_code == 200

        clock += timedelta(minutes=1)
        reply = await client.post(
            "/mcp", json=tool_call("get_tuik_data", QUERY), headers=headers("alice")
        )
        assert "parse_limit" in reply.json()["result"]["content"][0]["text"]
        assert upstream == []

        clock += timedelta(days=1)
        reply = await client.post(
            "/mcp", json=tool_call("get_tuik_data", QUERY), headers=headers("alice")
        )
        assert reply.json()["result"]["structuredContent"]["rows"]


async def test_unavailable_quota_store_refuses_requests_without_spending(tmp_path):
    async with (
        app_client(tmp_path) as (transport, _, upstream),
        httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers=ACCEPT) as client,
    ):
        other = sqlite3.connect(tmp_path / "private" / "quota.sqlite3")
        try:
            other.execute("BEGIN EXCLUSIVE")
            reply = await client.post("/mcp", json=INIT, headers=headers("alice"))
            assert reply.status_code == 503
            assert reply.json() == {"error": "quota_unavailable"}
        finally:
            other.close()
        assert upstream == []
        assert (await client.post("/mcp", json=INIT, headers=headers("alice"))).status_code == 200


async def test_issuer_admission_releases_slots(tmp_path):
    started, release = asyncio.Event(), asyncio.Event()
    count = 0

    async def block_introspection():
        nonlocal count
        count += 1
        if count == 4:
            started.set()
        await release.wait()

    async with (
        app_client(tmp_path, blocking_issuer=block_introspection) as (transport, introspections, _),
        httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers=ACCEPT) as client,
    ):
        async with asyncio.TaskGroup() as group:
            active = [
                group.create_task(client.post("/mcp", json=INIT, headers=headers("unknown")))
                for _ in range(4)
            ]
            try:
                await asyncio.wait_for(started.wait(), timeout=5)
                excess = await client.post("/mcp", json=INIT, headers=headers("bob"))
                assert excess.status_code == 503
                assert introspections == ["unknown"] * 4
            finally:
                release.set()
        assert all(request.result().status_code == 401 for request in active)
        assert (await client.post("/mcp", json=INIT, headers=headers("bob"))).status_code == 200


def test_issuer_introspection_cannot_forward_to_other_origin(tmp_path):
    with pytest.raises(ValueError, match="issuer HTTPS origin"):
        configuration(tmp_path, introspection_url="https://other.example.test/introspect")


@pytest.mark.parametrize("deadline", [False, True], ids=["disconnect", "deadline"])
async def test_abandoned_http_call_cancels_async_source(tmp_path, monkeypatch, deadline):
    started, cancelled, disconnect = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def blocked():
        if started.is_set():
            return
        started.set()
        try:
            await asyncio.Future()
        finally:
            cancelled.set()

    async with app_client(tmp_path, blocking_upstream=blocked) as (transport, _, _):
        sent = []

        async def app(scope, receive, send):
            # After the body, await the injected disconnect independently of the
            # HTTPX test transport, which normally waits for a complete response.
            body_finished = False

            async def receive_body():
                nonlocal body_finished
                if body_finished and not deadline:
                    await disconnect.wait()
                    return {"type": "http.disconnect"}
                message = await receive()
                body_finished = not message.get("more_body")
                return message

            async def record(message):
                sent.append(message)
                await send(message)

            await transport.app(scope, receive_body, record)

        # Keep the production timeout context, and arm it after the mock source starts.
        request_deadline = asyncio.timeout(None) if deadline else None
        with monkeypatch.context() as overrides:
            if request_deadline is not None:
                transport_asyncio = SimpleNamespace(
                    **(vars(asyncio) | {"timeout": lambda _: request_deadline})
                )
                overrides.setattr(http_transport, "asyncio", transport_asyncio)

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=ACCEPT
            ) as client:
                request = asyncio.create_task(
                    client.post(
                        "/mcp", headers=headers("alice"), json=tool_call("get_tuik_data", QUERY)
                    )
                )
                try:
                    await asyncio.wait_for(started.wait(), timeout=3)
                    if request_deadline is not None:
                        request_deadline.reschedule(asyncio.get_running_loop().time())
                        response = await asyncio.wait_for(request, timeout=3)
                        assert response.status_code == 504
                        assert response.json() == {"error": "request_timeout"}
                    else:
                        disconnect.set()
                        # HTTPX expects a response even though the peer has gone away.
                        with pytest.raises(AssertionError):
                            await asyncio.wait_for(request, timeout=3)
                        assert sent == []
                    await asyncio.wait_for(cancelled.wait(), timeout=3)
                finally:
                    request.cancel()
                    await asyncio.gather(request, return_exceptions=True)
        monkeypatch.setattr(http_transport, "DEADLINE", 3)
        async with httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers=ACCEPT) as fresh:
            result = await fresh.post(
                "/mcp",
                headers=headers("alice"),
                json=tool_call("get_tuik_resource", {"resource_id": FLOW}),
            )
            assert result.json()["result"]["structuredContent"]["id"] == FLOW


def tool_call(name, arguments=None):
    return {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments or {}},
    }


async def test_deadline_holds_parse_slot_until_thread_finishes(tmp_path, monkeypatch):
    original = files.parse_source
    started, release = threading.Event(), threading.Event()

    def slow_parse(*args, **kwargs):
        started.set()
        if not release.wait(timeout=5):
            raise AssertionError("test did not release the worker")
        return original(*args, **kwargs)

    monkeypatch.setattr(http_transport, "DEADLINE", 1.5)
    monkeypatch.setattr(files, "parse_source", slow_parse)
    async with (
        app_client(tmp_path) as (transport, _, _),
        httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers=ACCEPT) as client,
    ):

        async def submit(name, args=None):
            return await client.post("/mcp", headers=headers("alice"), json=tool_call(name, args))

        try:
            assert (await submit("get_tuik_data", QUERY)).status_code == 504
            assert started.is_set()
            busy = await submit("get_tuik_resource", {"resource_id": FLOW})
            assert "pilot_busy" in busy.json()["result"]["content"][0]["text"]
        finally:
            release.set()

        async def wait_for_slot():
            while True:
                result = (await submit("get_tuik_resource", {"resource_id": FLOW})).json()["result"]
                if not result.get("isError"):
                    return
                assert "pilot_busy" in result["content"][0]["text"]
                await asyncio.sleep(0.12)

        await asyncio.wait_for(wait_for_slot(), timeout=2)


async def test_four_caller_capacity_with_recorded_source(tmp_path):
    resource = pytest.importorskip("resource")
    pytest.importorskip("matplotlib")
    source_starts = []
    callers = ("alice", "bob", "carol", "dave")
    chart = {
        "resource_id": FLOW,
        "x": ["Zaman (2015-01)"],
        "y": ["Gözlem Değeri"],
        "decimal_separator": ",",
        "last": 6,
        "save": True,
    }
    async with (
        app_client(tmp_path, subjects=set(callers), source_starts=source_starts) as (
            transport,
            _,
            _,
        ),
        httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers=ACCEPT) as client,
    ):

        async def measured(caller, tool, args):
            start = time.perf_counter()
            reply = await client.post("/mcp", headers=headers(caller), json=tool_call(tool, args))
            elapsed = time.perf_counter() - start
            return reply.json()["result"], elapsed

        resource_args = {"resource_id": FLOW}
        workload = (
            ("get_tuik_data", QUERY),
            ("chart_tuik_data", chart),
            ("get_tuik_resource", resource_args),
            ("get_tuik_resource", resource_args),
        )
        cold = await asyncio.gather(
            *(measured(caller, *job) for caller, job in zip(callers, workload, strict=True))
        )
        warm = []
        for _ in range(3):
            warm.extend(
                await asyncio.gather(
                    *(measured(caller, "get_tuik_resource", resource_args) for caller in callers)
                )
            )
        assert all(not result.get("isError") for result, _ in cold + warm)
        assert cold[0][0]["structuredContent"]["rows"]
        assert cold[1][0]["structuredContent"]["artifact"]["files"]

        assert len(source_starts) == 2
        interval = source_starts[1][1] - source_starts[0][1]
        assert interval >= 0.49
        for _ in range(6):
            assert (
                await client.post("/mcp", headers=headers("alice"), json=INIT)
            ).status_code == 200
        quota = await client.post("/mcp", headers=headers("alice"), json=INIT)
        assert quota.status_code == 429
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        rss_mib = rss / (1024**2 if sys.platform == "darwin" else 1024)
        # For these small cohorts nearest-rank p95 is the slowest sample.
        print(
            json.dumps(
                {
                    "cold_parse_save_ms": [round(seconds * 1_000, 1) for _, seconds in cold[:2]],
                    "warm_metadata_samples": len(warm),
                    "warm_metadata_p95_ms": round(max(seconds for _, seconds in warm) * 1_000, 1),
                    "peak_process_rss_mib": round(rss_mib, 1),
                    "mock_source_start_offsets_ms": [0, round(interval * 1_000, 1)],
                    "quota_status": quota.status_code,
                }
            )
        )
