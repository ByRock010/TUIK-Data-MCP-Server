"""Generate the two portable office-pilot inputs from a synthetic source."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

import httpx
from openpyxl import load_workbook
from pptx import Presentation
from test_report_pptx import briefing
from test_reports import DATA, RATE, RESOURCE

from tuik_mcp.artifacts import MANIFEST
from tuik_mcp.clients.base import HttpClient
from tuik_mcp.config import Settings
from tuik_mcp.services.catalog import CatalogService

FLOW = RESOURCE.removeprefix("flow:")
TITLE = "İşgücü göstergeleri (sentetik Office denemesi)"


def fixture(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/api/tr/dataflows":
        return httpx.Response(200, json=[{"id": FLOW, "name": TITLE, "downloadable": True}])
    if request.url.path == f"/api/tr/dataflows/{FLOW}/file/csv":
        return httpx.Response(200, content=DATA, headers={"content-type": "text/csv"})
    raise ValueError(f"Unexpected synthetic Office request: {request.url.path}")


async def prepare(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=False)
    settings = Settings(
        artifact_dir=str(output / "bundles"), min_interval_seconds=0, download_interval_seconds=0
    )
    http = HttpClient(settings, httpx.MockTransport(fixture))
    catalog = CatalogService(http)
    try:
        workbook = await catalog.workbooks.export(
            RESOURCE, filters=RATE, period_from="2026-01", period_to="2026-03"
        )
        report = await catalog.report(briefing() | {"title": TITLE}, pptx=True)
        if report.status != "ok":
            raise ValueError("The synthetic evidence did not produce a validated briefing.")
        evidence = {}
        for name, artifact in (
            ("tuik-observations.xlsx", workbook.artifact),
            ("report.pptx", report.artifact),
        ):
            content, _ = catalog.artifacts.read(artifact.artifact_id, name)
            manifest, _ = catalog.artifacts.read(artifact.artifact_id, MANIFEST)
            file_hash = hashlib.sha256(content).hexdigest()
            original = next(item for item in json.loads(manifest)["files"] if item["name"] == name)
            if original["sha256"] != file_hash:
                raise ValueError(f"Manifest hash differs for {name}")
            (output / name).write_bytes(content)
            evidence[name] = {
                "manifest_uri": str(artifact.manifest_uri),
                "sha256": file_hash,
            }
        sheet = load_workbook(output / "tuik-observations.xlsx")
        slides = Presentation(output / "report.pptx")
        sources = {
            key: value for key, value in sheet["Sources and Methods"].values if key is not None
        }
        if sources["Resource"] != TITLE or sources["Resource ID"] != RESOURCE:
            raise ValueError("Workbook metadata did not identify the synthetic labour fixture.")
        evidence["local_readback"] = {
            "resource": sources["Resource"],
            "resource_id": sources["Resource ID"],
            "source_locator": sources["Official page"],
            "workbook_tabs": sheet.sheetnames,
            "workbook_chart_count": len(sheet["Analysis"]._charts),
            "normalized_rows": list(sheet["Normalized Data"].values),
            "slide_count": len(slides.slides),
            "slide_chart_count": sum(
                shape.has_chart for slide in slides.slides for shape in slide.shapes
            ),
        }
        (output / "local-evidence.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
        )
    finally:
        await catalog.close()
        await http.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New, local output directory")
    asyncio.run(prepare(parser.parse_args().output))
