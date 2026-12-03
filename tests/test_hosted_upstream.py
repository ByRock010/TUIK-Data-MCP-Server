import asyncio

import httpx
import pytest

from tuik_mcp.clients import hosted
from tuik_mcp.clients.base import HttpClient, SourceError
from tuik_mcp.clients.hosted import COOLDOWN_SECONDS, FAILURE_LIMIT, HostedHttpClient
from tuik_mcp.config import CLASSIFICATION, PORTAL, Settings

SOURCE = f"{PORTAL}/api/tr/dataflows"


async def fails(client, code, url=SOURCE):
    with pytest.raises(SourceError) as error:
        await client.request("GET", url, classify_status=True)
    assert error.value.code == code


@pytest.mark.parametrize(
    "status, code",
    [
        (429, "upstream_rate_limited"),
        (503, "upstream_unavailable"),
        (None, "upstream_timeout"),
    ],
)
async def test_breaker_is_per_host_and_leaves_stdio_unchanged(monkeypatch, status, code):
    monkeypatch.setattr(hosted, "monotonic", lambda: 100)
    calls = []

    def source(request):
        calls.append(str(request.url))
        if request.url.host == httpx.URL(CLASSIFICATION).host:
            return httpx.Response(200)
        if status is None:
            raise httpx.ReadTimeout("source timed out", request=request)
        return httpx.Response(status)

    settings = Settings(attempts=1, min_interval_seconds=0)
    client = HostedHttpClient(settings, httpx.MockTransport(source))
    stdio = HttpClient(settings, httpx.MockTransport(source))
    try:
        for _ in range(FAILURE_LIMIT):
            await fails(client, code)
        await fails(client, "upstream_circuit_open")
        assert calls == [SOURCE] * FAILURE_LIMIT
        assert (await client.request("GET", CLASSIFICATION)).status_code == 200
        for _ in range(FAILURE_LIMIT + 1):
            await fails(stdio, code)
        assert calls.count(SOURCE) == 2 * FAILURE_LIMIT + 1
    finally:
        await client.close()
        await stdio.close()


async def test_single_recovery_probe_handles_cancellation_and_failure(monkeypatch):
    now = 0
    monkeypatch.setattr(hosted, "monotonic", lambda: now)
    probe_started = asyncio.Event()
    release_probe = asyncio.Event()
    calls = 0
    status = 503
    delay = False

    async def source(_request):
        nonlocal calls
        calls += 1
        if delay:
            probe_started.set()
            await release_probe.wait()
        return httpx.Response(status)

    client = HostedHttpClient(
        Settings(attempts=1, min_interval_seconds=0), httpx.MockTransport(source)
    )
    try:
        for _ in range(FAILURE_LIMIT):
            await fails(client, "upstream_unavailable")
        now += COOLDOWN_SECONDS
        delay = True
        probe = asyncio.create_task(client.request("GET", SOURCE))
        try:
            await asyncio.wait_for(probe_started.wait(), timeout=2)
            await fails(client, "upstream_circuit_open")
            assert calls == FAILURE_LIMIT + 1
        finally:
            probe.cancel()
            with pytest.raises(asyncio.CancelledError):
                await probe

        delay = False
        await fails(client, "upstream_unavailable")
        await fails(client, "upstream_circuit_open")
        assert calls == FAILURE_LIMIT + 2

        now += COOLDOWN_SECONDS
        status = 404
        await fails(client, "upstream_not_found")
        status = 200
        for _ in range(2):
            assert (await client.request("GET", SOURCE)).status_code == 200
        assert calls == FAILURE_LIMIT + 5
    finally:
        await client.close()


async def test_late_success_cannot_clear_an_open_circuit(monkeypatch):
    monkeypatch.setattr(hosted, "monotonic", lambda: 100)
    late_url = f"{PORTAL}/slow"
    started = asyncio.Event()
    release = asyncio.Event()

    async def source(request):
        if str(request.url) == late_url:
            started.set()
            await release.wait()
            return httpx.Response(200)
        return httpx.Response(503)

    client = HostedHttpClient(
        Settings(attempts=1, min_interval_seconds=0), httpx.MockTransport(source)
    )
    late = asyncio.create_task(client.request("GET", late_url))
    try:
        await asyncio.wait_for(started.wait(), timeout=2)
        for _ in range(FAILURE_LIMIT):
            await fails(client, "upstream_unavailable")
        release.set()
        assert (await asyncio.wait_for(late, timeout=2)).status_code == 200
        await fails(client, "upstream_circuit_open")
    finally:
        release.set()
        await asyncio.gather(late, return_exceptions=True)
        await client.close()
