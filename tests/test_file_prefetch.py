import asyncio
from contextvars import ContextVar
from types import SimpleNamespace

import httpx
import pytest

from tuik_mcp.clients import base, tuik_portal
from tuik_mcp.clients.base import HttpClient
from tuik_mcp.clients.hosted import HostedHttpClient
from tuik_mcp.clients.tuik_portal import TuikPortal
from tuik_mcp.config import PORTAL, Settings
from tuik_mcp.models.dataset import DownloadLink
from tuik_mcp.services.catalog import CatalogService
from tuik_mcp.services.files import FileStore

DOWNLOAD = f"{PORTAL}/api/tr/data/downloads"


def link(name):
    return DownloadLink(title=name, source_url=f"{DOWNLOAD}?file={name}")


def csv_file(value):
    return httpx.Response(
        200, headers={"Content-Type": "text/csv"}, text=f"year;value\n2025;{value}\n"
    )


async def drained(files):
    async with asyncio.timeout(2):
        while (status := files.prefetch_diagnostics())["in_flight"] or status["queued"]:
            await asyncio.sleep(0)


@pytest.mark.parametrize("client_class", [HttpClient, HostedHttpClient])
@pytest.mark.parametrize(("download_interval", "min_interval"), [(6, 1), (1, 6)])
async def test_shared_pacing_for_redirects_and_retries(
    monkeypatch, client_class, download_interval, min_interval
):
    clock = 100.0
    requests = []

    async def sleep(seconds):
        nonlocal clock
        clock += seconds
        await asyncio.sleep(0)

    for module in (base, tuik_portal):
        monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=lambda: clock))
        monkeypatch.setattr(module, "asyncio", SimpleNamespace(sleep=sleep, Lock=asyncio.Lock))

    def handler(request):
        name = request.url.params.get("file")
        if requests and clock - requests[-1][1] < max(download_interval, min_interval):
            pytest.fail("A file attempt would receive a TÜİK wait page")
        requests.append((name, clock))
        if name == "first" and len(requests) == 1:
            return httpx.Response(302, headers={"Location": str(link("redirect").source_url)})
        if name == "redirect":
            return httpx.Response(503)
        return csv_file(name)

    settings = Settings(
        prefetch_queue_size=2,
        download_interval_seconds=download_interval,
        min_interval_seconds=min_interval,
    )
    http = client_class(settings, httpx.MockTransport(handler))
    files = FileStore(TuikPortal(http))
    try:
        files.prefetch([("first", link("first")), ("later", link("later"))])
        async with asyncio.timeout(2):
            while files._prefetch_metadata.get("first", touch=False) is None:
                await asyncio.sleep(0)
        assert (await files.download("urgent", link("urgent"))).link.verified
        assert [name for name, _ in requests] == ["first", "redirect", "first", "urgent"]
        assert files.prefetch_diagnostics()["queued"] == 1
        first = await files.download("first", link("rotated"))
        assert first.link.source_url == link("first").source_url
        assert first.link.verified and first.link.format == "csv"
        assert first.link.size_bytes == len(first.body)
        assert files.prefetch_diagnostics()["hits"] == 1
        assert files.prefetch_diagnostics()["misses"] == 1
    finally:
        await files.close()
        await http.close()


async def test_prefetch_deduplicates_and_prioritizes_demand_after_cancellation():
    entered = asyncio.Event()
    release = asyncio.Event()
    requests = []
    caller = ContextVar("caller")

    async def handler(request):
        name = request.url.params.get("file")
        requests.append(name)
        if name == "first":
            assert caller.get(None) is None
            entered.set()
            await release.wait()
        return csv_file(name)

    settings = Settings(prefetch_queue_size=2, min_interval_seconds=0, download_interval_seconds=0)
    http = HostedHttpClient(settings, httpx.MockTransport(handler))
    files = FileStore(TuikPortal(http))
    token = caller.set("one-caller")
    try:
        files.prefetch((name, link(name)) for name in ("first", "later", "overflow"))
        await asyncio.wait_for(entered.wait(), 2)
        files.prefetch([("first", link("rotated")), ("later", link("later"))])
        cancelled = asyncio.create_task(files.download("first", link("rotated")))
        survivor = asyncio.create_task(files.download("first", link("rotated")))
        urgent = asyncio.create_task(files.download("urgent", link("urgent")))
        await asyncio.sleep(0)
        cancelled.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled
        release.set()
        original, _ = await asyncio.gather(survivor, urgent)
        await drained(files)
        cached = await files.download("first", link("rotated"))
        assert original == cached
        assert original.link.source_url == link("first").source_url
        assert requests == ["first", "urgent", "later"]
    finally:
        caller.reset(token)
        await files.close()
        await http.close()


async def test_foreground_cancel_and_shutdown_release_the_transport():
    entered = asyncio.Event()
    settled = asyncio.Event()

    async def handler(_request):
        entered.set()
        try:
            await asyncio.Future()
        finally:
            settled.set()

    settings = Settings(prefetch_queue_size=2, min_interval_seconds=0, download_interval_seconds=0)
    http = HttpClient(settings, httpx.MockTransport(handler))
    files = FileStore(TuikPortal(http))
    try:
        demand = asyncio.create_task(files.download("demand", link("demand")))
        await asyncio.wait_for(entered.wait(), 2)
        demand.cancel()
        with pytest.raises(asyncio.CancelledError):
            await demand
        assert settled.is_set()
        entered.clear()
        settled.clear()
        files.prefetch([("background", link("background")), ("later", link("later"))])
        await asyncio.wait_for(entered.wait(), 2)
        await files.close()
        assert settled.is_set()
        status = files.prefetch_diagnostics()
        assert status["queued"] == status["in_flight"] == 0
    finally:
        await files.close()
        await http.close()


async def test_prefetch_shares_file_budget_without_evicting_active_files():
    sizes = {"active": 300, "unused": 500, "too_big_for_spare_space": 900, "demand": 650}

    def handler(request):
        name = request.url.params.get("file")
        return csv_file(name[0] * sizes[name])

    settings = Settings(
        prefetch_queue_size=2,
        min_interval_seconds=0,
        download_interval_seconds=0,
        parse_cache_bytes=1024,
    )
    http = HttpClient(settings, httpx.MockTransport(handler))
    files = FileStore(TuikPortal(http))
    try:
        active = await files.download("active", link("active"))
        files.prefetch([(name, link(name)) for name in ("unused", "too_big_for_spare_space")])
        await drained(files)
        assert files._prefetch_metadata.get("unused") is not None
        assert files._prefetch_metadata.get("too_big_for_spare_space") is None
        assert len(active.body) < files.cache.size_bytes <= settings.parse_cache_bytes
        await files.download("demand", link("demand"))
        assert (await files.download("active", link("rotated"))) == active
        unused = files._prefetch_metadata.get("unused")
        assert files.cache.get("body:" + unused[2]) is None
    finally:
        await files.close()
        await http.close()


@pytest.mark.parametrize("mode", ["disabled", "search", "startup"])
async def test_catalog_warms_official_dataset_candidates(mode):
    ids = ["DF_TEST_A+V1.0", "DF_TEST_B+V1.0"]
    records = [{"id": key, "name": "Fiyat " + key, "downloadable": True} for key in ids]
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/api/tr/dataflows":
            return httpx.Response(200, json=records)
        return csv_file(1)

    settings = Settings(
        prefetch_queue_size=0 if mode == "disabled" else 2,
        min_interval_seconds=0,
        download_interval_seconds=0,
        prefetch_resource_ids=[f"flow:{key}" for key in ids],
    )
    http = HttpClient(settings, httpx.MockTransport(handler))
    catalog = CatalogService(http)
    try:
        if mode == "startup":
            catalog.start_prefetch()
            await catalog._startup_prefetch
        else:
            results = await catalog.search_datasets("Fiyat")
            assert len(results.results) == 2
        await drained(catalog.files)
        if mode == "disabled":
            assert calls == ["/api/tr/dataflows"]
        for key in ids:
            data = await catalog.data(f"flow:{key}", limit=1)
            assert data.rows == [{"year": "2025", "value": "1"}]
        assert calls == ["/api/tr/dataflows", *(f"/api/tr/dataflows/{key}/file/csv" for key in ids)]
        assert catalog.files.prefetch_diagnostics()["hits"] == (0 if mode == "disabled" else 2)
    finally:
        await catalog.close()
        await http.close()
