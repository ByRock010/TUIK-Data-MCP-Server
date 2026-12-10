"""Replay the pinned sector briefing examples from retained TÜİK responses (#97).

Each example pins its sources by SHA-256. TÜİK replaces a dataflow file when it
publishes a new month, so a live replay of an older pin returns
`snapshot_changed`. This script serves the reviewed responses retained in
`tests/fixtures/sector_briefings` instead, so a clean checkout reproduces the
same XLSX, PPTX and PDF files without network access:

    python scripts/replay_sector_briefing.py OUTPUT [--sector finance] [--language en]

`--record DIR` fetches the current official responses for every example
instead (network required) and writes them, compressed, with an index. Review
the new bytes and values before replacing the retained set and the pins.
"""

import argparse
import asyncio
import gzip
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import get_args

import httpx

from tuik_mcp.clients.base import HttpClient
from tuik_mcp.config import Settings
from tuik_mcp.models.common import now
from tuik_mcp.models.report import Language, ThemePreset
from tuik_mcp.reports.sectors import Sector, sector_spec
from tuik_mcp.server import respond
from tuik_mcp.services.catalog import CatalogService

RETAINED = Path(__file__).resolve().parents[1] / "tests/fixtures/sector_briefings"
FORMATS = ("report.xlsx", "report.pptx", "report.pdf")
THEMES = {"tr": "publication", "en": "institutional"}


class Replay(httpx.AsyncBaseTransport):
    """Serves only the retained exchanges; any other request fails the replay."""

    def __init__(self, root: Path = RETAINED):
        self.root = root
        index = json.loads((root / "exchanges.json").read_text(encoding="utf-8"))
        self.exchanges = {(item["method"], item["url"]): item for item in index}
        self.unknown: list[str] = []
        self.served: dict | None = None

    def clock(self) -> datetime:
        """The recorded retrieval time of the response just served, not the replay time."""
        return datetime.fromisoformat(self.served["retrieved_at"])

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        item = self.exchanges.get((request.method, str(request.url)))
        if item is None:
            self.unknown.append(f"{request.method} {request.url}")
            return httpx.Response(404, text="Not retained", request=request)
        body = gzip.decompress((self.root / item["file"]).read_bytes())
        if hashlib.sha256(body).hexdigest() != item["sha256"]:
            raise ValueError(f"{item['file']} differs from its recorded SHA-256")
        self.served = item
        headers = {"content-type": item["content_type"]} if item["content_type"] else {}
        return httpx.Response(item["status"], headers=headers, content=body, request=request)


class Recorder(httpx.AsyncBaseTransport):
    def __init__(self, output: Path):
        self.output = output
        self.inner = httpx.AsyncHTTPTransport(
            proxy=os.environ.get("HTTPS_PROXY"), verify=os.environ.get("SSL_CERT_FILE", True)
        )
        self.index: dict[tuple[str, str], dict] = {}
        self.served: dict | None = None

    def clock(self) -> datetime:
        return datetime.fromisoformat(self.served["retrieved_at"])

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await self.inner.handle_async_request(request)
        body = await response.aread()
        digest = hashlib.sha256(body).hexdigest()
        (self.output / f"{digest}.gz").write_bytes(gzip.compress(body, 9, mtime=0))
        self.served = self.index[(request.method, str(request.url))] = {
            "method": request.method,
            "url": str(request.url),
            "status": response.status_code,
            "content_type": response.headers.get("content-type"),
            "retrieved_at": now().isoformat(),
            "sha256": digest,
            "bytes": len(body),
            "file": f"{digest}.gz",
        }
        headers = {"content-type": response.headers.get("content-type", "")}
        return httpx.Response(response.status_code, headers=headers, content=body, request=request)

    async def aclose(self) -> None:
        await self.inner.aclose()


def examples(sector: str, language: str) -> list[tuple[Sector, Language, ThemePreset]]:
    sectors = get_args(Sector) if sector == "all" else (sector,)
    languages = ("tr", "en") if language == "all" else (language,)
    return [(s, lang, THEMES[lang]) for s in sectors for lang in languages]


async def build(transport, output: Path, selected, *, paced: bool = False) -> list[dict]:
    settings = Settings(artifact_dir=str(output / "store"))
    if not paced:
        settings = settings.model_copy(
            update={"min_interval_seconds": 0, "download_interval_seconds": 0, "attempts": 1}
        )
    http = HttpClient(settings, transport)
    catalog = CatalogService(http)
    # Provenance keeps each source's recorded retrieval time; the replay time is separate.
    catalog.files.clock = transport.clock
    results = []
    try:
        for sector, language, theme in selected:
            spec = sector_spec(sector, language, theme)
            payload = await respond(catalog.report(spec, xlsx=True, pptx=True, pdf=True))
            result = {"sector": sector, "language": language, "theme": theme}
            result["status"] = payload["status"]
            result["replayed_at"] = now().isoformat()
            if payload["status"] != "ok":
                result["message"] = payload.get("message")
                results.append(result)
                continue
            artifact_id = payload["artifact"]["artifact_id"]
            names = [f["name"] for f in payload["artifact"]["files"]]
            result["files"] = {}
            for name in ("report.json", *FORMATS):
                if name not in names:
                    continue
                content, _ = catalog.artifacts.read(artifact_id, name)
                path = output / f"{sector}-{language}-{name}"
                path.write_bytes(content)
                result["files"][name] = hashlib.sha256(content).hexdigest()
            report = json.loads(catalog.artifacts.read(artifact_id, "report.json")[0])
            result["values"] = {
                e["key"]: e.get("display") for e in report["evidence"] if e.get("display")
            }
            result["retrieved_at"] = report["retrieved_at"]
            results.append(result)
    finally:
        await catalog.close()
        await http.close()
    return results


def complete(results: list[dict]) -> bool:
    return all(r["status"] == "ok" and set(FORMATS) <= set(r.get("files", {})) for r in results)


async def main(args) -> int:
    selected = examples(args.sector, args.language)
    args.output.mkdir(parents=True, exist_ok=False)
    if args.record:
        args.record.mkdir(parents=True, exist_ok=False)
        transport = Recorder(args.record)
        results = await build(transport, args.output, selected, paced=True)
        index = sorted(transport.index.values(), key=lambda item: item["url"])
        (args.record / "exchanges.json").write_text(
            json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    else:
        transport = Replay()
        results = await build(transport, args.output, selected)
        if transport.unknown:
            results.append(
                {"status": "error", "message": "Not retained", "requests": transport.unknown}
            )
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if complete(results) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New, local output directory")
    parser.add_argument("--sector", choices=["all", *get_args(Sector)], default="all")
    parser.add_argument("--language", choices=["all", "tr", "en"], default="all")
    parser.add_argument(
        "--record", type=Path, help="Fetch current responses into this new directory"
    )
    sys.exit(asyncio.run(main(parser.parse_args())))
