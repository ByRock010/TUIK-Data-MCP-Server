"""Measure two hosted CSV reads from retained files, with no network calls."""

import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter

import httpx

from tuik_mcp.clients.hosted import HostedHttpClient
from tuik_mcp.config import Settings
from tuik_mcp.services.catalog import CatalogService

FIXTURES = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "databrowser"
SOURCES = {
    "DF_TUFE_SDMX_TT05+V1.0": ("Özel kapsamlı TÜFE endeksi", "prices-selected.csv"),
    "DF_SANAYI_URETIM_ENDEKS_ANA_C+V1.0": ("Sanayi üretim endeksi", "industry-selected.csv"),
}


async def measure(queue_size: int) -> dict:
    requests = []

    async def serve(request):
        await asyncio.sleep(0.050)
        if request.url.path == "/api/tr/dataflows":
            return httpx.Response(
                200,
                json=[
                    {"id": key, "name": title, "downloadable": True}
                    for key, (title, _) in SOURCES.items()
                ],
            )
        key = request.url.path.split("/")[-3]
        requests.append(key)
        return httpx.Response(
            200,
            content=(FIXTURES / SOURCES[key][1]).read_bytes(),
            headers={"Content-Type": "text/csv"},
        )

    client = HostedHttpClient(Settings(prefetch_queue_size=queue_size), httpx.MockTransport(serve))
    catalog = CatalogService(client)
    try:
        start = perf_counter()
        results = await catalog.search_datasets("endeksi", limit=2)
        search_ms = round(1000 * (perf_counter() - start), 1)
        assert len(results.results) == 2
        await asyncio.sleep(15)  # Fixed gap for selecting the results before reading.
        timings = {}
        hashes = []
        for stage in ("first_reads_ms", "repeat_reads_ms"):
            start = perf_counter()
            snapshots = []
            for result in results.results:
                data = await catalog.data(result.id, limit=1)
                assert data.status == "ok" and data.snapshot_id and data.rows
                snapshots.append(data.snapshot_id)
            timings[stage] = round(1000 * (perf_counter() - start), 1)
            hashes.append(snapshots)
        assert hashes[0] == hashes[1] and sorted(requests) == sorted(SOURCES)
        return {
            "queue_size": queue_size,
            "search_ms": search_ms,
            **timings,
            "file_requests": len(requests),
            "snapshot_sha256": hashes[0],
        }
    finally:
        await catalog.close()
        await client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queue_size", type=int, choices=(0, 2))
    args = parser.parse_args()
    print(json.dumps(asyncio.run(measure(args.queue_size)), indent=2))
