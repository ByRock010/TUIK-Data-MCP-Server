import csv
import hashlib
import importlib.util
import io
import json
from pathlib import Path

import httpx
import pytest

from tuik_mcp.artifacts import ArtifactStore
from tuik_mcp.clients.base import HttpClient
from tuik_mcp.config import Settings
from tuik_mcp.parsers.spreadsheet import Cell, Sheet
from tuik_mcp.utils.normalization import turkish_casefold

FIXTURE_XLS = bytes.fromhex("d0cf11e0a1b11ae1") + b"synthetic workbook"


@pytest.fixture
def regional():
    script = Path(__file__).parents[1] / "scripts/regional_population.py"
    spec = importlib.util.spec_from_file_location("regional_population", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def audited_layout(regional):
    audit = json.loads(regional.AUDIT.read_text(encoding="utf-8"))
    codes = audit["crosswalk"]
    total = sum(range(1, 82))
    sheet = Sheet(
        "t1",
        [
            [],
            [],
            [],
            [Cell(), Cell(2024), Cell(2025)],
            [Cell("Toplam-Total"), Cell(total), Cell(2 * total)],
            *([Cell(row["labour_label"]), Cell(i), Cell(2 * i)] for i, row in enumerate(codes, 1)),
        ],
    )
    return audit, sheet


@pytest.mark.parametrize("bad", ["duplicate", "unknown", "missing", "fractional", "totals"])
def test_refuses_an_invalid_province_join_or_count(regional, audited_layout, bad):
    audit, sheet = audited_layout
    by_label = {turkish_casefold(row["official_label"]): row["ibbs3"] for row in audit["crosswalk"]}
    match bad:
        case "duplicate":
            sheet.rows[6][0] = sheet.rows[5][0]
            error = "duplicate province"
        case "unknown":
            sheet.rows[5][0] = Cell("Foreign label")
            error = "Unmatched"
        case "missing":
            sheet.rows[5][2] = Cell()
            error = "published integer"
        case "fractional":
            sheet.rows[5][2] = Cell(2.5)
            error = "published integer"
        case "totals":
            sheet.rows[4][2] = Cell(0)
            error = "national reference"
    with pytest.raises(ValueError, match=error):
        regional.province_rows(sheet, 2025, by_label)


def recorded_transport(regional, calls):
    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/api/tr/press/53899":
            return httpx.Response(
                200,
                json={
                    "isError": False,
                    "data": {
                        "id": 53899,
                        "date": "2026-02-09T10:00:00",
                        "title": "ADNKS",
                        "tables": [
                            {
                                "type": "xls",
                                "title": regional.TITLE,
                                "url": "/api/tr/data/downloads?t=t&pid=53899&p=fixture",
                            }
                        ],
                    },
                },
            )
        assert request.url.path == "/api/tr/data/downloads"
        return httpx.Response(200, content=FIXTURE_XLS)

    return httpx.MockTransport(handler)


async def test_pinned_workbook_comparison_saves_a_traceable_bundle(
    regional, audited_layout, tmp_path, monkeypatch
):
    audit, sheet = audited_layout
    digest = hashlib.sha256(FIXTURE_XLS).hexdigest()
    audit["inputs"]["population.xls"]["sha256"] = digest
    path = tmp_path / "audit.json"
    path.write_text(json.dumps(audit), encoding="utf-8")
    monkeypatch.setattr(regional, "AUDIT", path)

    def load(body, fmt, limits):
        assert body == FIXTURE_XLS and fmt == "xls" and limits.max_cells == 20_000
        return [sheet]

    monkeypatch.setattr(regional, "load_sheets", load)
    codes = ["TR510", "TR100"]
    settings = Settings(min_interval_seconds=0, download_interval_seconds=0)
    calls = []
    store = ArtifactStore(settings, root=tmp_path / "bundles")
    http = HttpClient(settings, recorded_transport(regional, calls))
    try:
        summary = await regional.compare(2024, codes, http, store)
    finally:
        await http.close()
    assert calls == ["/api/tr/press/53899", "/api/tr/data/downloads"]
    manifest = store.manifest(summary.artifact_id)
    (source,) = manifest.inputs
    assert source.sha256 == digest and source.selection["ibbs3"] == sorted(codes)
    assert source.retained_as == "population-source.xls"
    content, _ = store.read(summary.artifact_id, "population.json")
    comparison = json.loads(content)
    assert comparison["snapshot_id"] == f"sha256:{digest}"
    assert comparison["unit"] == "persons" and comparison["period"] == 2024
    assert comparison["national_reference"] == {
        "code": "TR",
        "population": sum(range(1, 82)),
        "source_cell": "t1!B5",
    }
    assert [row["ibbs3"] for row in comparison["rows"]] == sorted(codes)
    assert comparison["rows"][0]["province"] == "İstanbul"
    assert comparison["rows"][0]["source_cell"] == "t1!B6"
    content, _ = store.read(summary.artifact_id, "population.csv")
    rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
    assert rows[0]["population"] == "1" and rows[0]["snapshot_id"] == comparison["snapshot_id"]
    content, _ = store.read(summary.artifact_id, "crosswalk.json")
    assert len(json.loads(content)["rows"]) == 81


@pytest.mark.parametrize(
    "codes, expected_calls, error",
    [
        (["TR"], 0, "Unsupported"),
        (["TR51"], 0, "Unsupported"),
        (["TR100", "TR100"], 0, "distinct"),
        ([], 2, "snapshot changed"),
    ],
)
async def test_unsupported_codes_or_changed_snapshot_never_save(
    regional, tmp_path, codes, expected_calls, error
):
    settings = Settings(min_interval_seconds=0, download_interval_seconds=0)
    calls = []
    store = ArtifactStore(settings, root=tmp_path / "bundles")
    http = HttpClient(settings, recorded_transport(regional, calls))
    try:
        with pytest.raises(ValueError, match=error):
            await regional.compare(2025, codes, http, store)
    finally:
        await http.close()
    assert len(calls) == expected_calls and not store.root.exists()
