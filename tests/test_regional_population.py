import csv
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from xml.etree import ElementTree

import httpx
import pytest

from tuik_mcp.artifacts import ArtifactStore
from tuik_mcp.clients.base import HttpClient
from tuik_mcp.config import Settings
from tuik_mcp.models.common import now
from tuik_mcp.parsers.spreadsheet import Cell, Sheet
from tuik_mcp.province_map import ProvinceMapSpec, make_spec, read_boundaries, render_map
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


@pytest.mark.parametrize("year,codes", [(2024, []), (2025, ["TR100"])])
async def test_map_rejects_unsupported_scope_before_fetching(regional, year, codes):
    with pytest.raises(ValueError, match="only annual 2025 ADNKS"):
        await regional.compare(year, codes, None, None, with_map=True)


async def test_map_bundle_pins_boundaries_and_exact_values(
    regional, audited_layout, monkeypatch, tmp_path
):
    pytest.importorskip("matplotlib")
    audit, sheet = audited_layout
    source_digest = hashlib.sha256(FIXTURE_XLS).hexdigest()
    audit["inputs"]["population.xls"]["sha256"] = source_digest
    audit_file = tmp_path / "audit.json"
    audit_file.write_text(json.dumps(audit), encoding="utf-8")
    monkeypatch.setattr(regional, "AUDIT", audit_file)
    monkeypatch.setattr(regional, "load_sheets", lambda *args: [sheet])
    settings = Settings(min_interval_seconds=0, download_interval_seconds=0)
    store = ArtifactStore(settings, root=tmp_path / "bundles")
    http = HttpClient(settings, recorded_transport(regional, []))
    try:
        summary = await regional.compare(2025, [], http, store, with_map=True)
    finally:
        await http.close()

    manifest = store.manifest(summary.artifact_id)
    assert manifest.kind == "regional_choropleth"
    population, boundary = manifest.inputs
    assert population.sha256 == source_digest and len(population.selection["ibbs3"]) == 81
    assert boundary.selection["source_geometry_date"] == "2014-03-30"
    assert boundary.selection["license"] == "CC BY 3.0 IGO"

    def read(name):
        return store.read(summary.artifact_id, name)[0]

    geometry = read("province-boundaries.geojson")
    sha256 = hashlib.sha256(geometry).hexdigest()
    spec = ProvinceMapSpec.model_validate_json(read("chart-spec.json"))
    codes = [f["properties"]["ibbs3"] for f in json.loads(geometry)["features"]]
    assert codes == spec.ibbs3 == sorted(population.selection["ibbs3"])
    assert len(set(codes)) == 81 and "TR" not in codes
    assert sha256 == boundary.selection["payload_sha256"] == spec.boundary_sha256
    assert spec.period == 2025 and spec.unit == "kişi"
    crosswalk = json.loads(read("crosswalk.json"))["rows"]
    assert {row["ibbs3"] for row in crosswalk} == set(codes)
    assert next(row for row in crosswalk if row["ibbs3"] == "TR100")["hdx_adm1"] == "TUR.034"
    rows = list(csv.DictReader(io.StringIO(read("population.csv").decode("utf-8-sig"))))
    assert [(r["ibbs3"], int(r["population"])) for r in rows] == list(
        zip(spec.ibbs3, spec.series[0].values, strict=True)
    )
    assert all(r["status"] == "valid" and r["source_cell"].startswith("t1!C") for r in rows)

    svg = read("province-map.svg")
    png = read("province-map.png")
    assert len(svg) < 2 * 1024 * 1024 and len(png) < 512 * 1024
    from PIL import Image

    with Image.open(io.BytesIO(png)) as image:
        assert image.size == (1540, 840)
        image.verify()
    root = ElementTree.fromstring(svg)
    ids = {node.get("id") for node in root.iter()}
    assert set(codes) <= ids and "TR" not in ids
    assert "ŞANLIURFA".encode() in svg and b"CC BY 3.0 IGO" in svg


def test_map_keeps_zero_separate_from_gaps_and_bin_cutoffs():
    pytest.importorskip("matplotlib")
    metadata, _, features = read_boundaries()
    rows = [
        {"ibbs3": feature["properties"]["ibbs3"], "population": 40_000, "status": "valid"}
        for feature in features
    ]
    for row, (value, status) in zip(
        rows,
        (
            (0, "valid"),
            (None, "missing"),
            (None, "confidential"),
            (249_999, "valid"),
            (250_000, "valid"),
            (2_000_000, "valid"),
        ),
        strict=False,
    ):
        row.update(population=value, status=status)

    def spec_for(rows):
        return make_spec(
            features,
            rows,
            metadata,
            resource_id="fixture",
            source_url="https://example.invalid",
            retrieved_at=now(),
            snapshot_id="audit-fixture",
        )

    spec = spec_for(rows)
    assert spec.series[0].values[:6] == [0, None, None, 249_999, 250_000, 2_000_000]
    assert spec.series[0].states[:3] == ["ok", "missing", "missing"]
    assert "2 il taralı" in spec.alt_text
    assert [(b.minimum, b.maximum) for b in spec.bins] == [
        (0, 249_999),
        (250_000, 499_999),
        (500_000, 999_999),
        (1_000_000, 1_999_999),
        (2_000_000, None),
    ]
    svg = ElementTree.fromstring(render_map(spec, features, metadata)["svg"])
    visible = {node.get("id"): node for node in svg.iter()}

    def fill(index):
        path = next(
            node for node in visible[spec.ibbs3[index]].iter() if node.tag.endswith("}path")
        )
        return path.get("style")

    assert spec.bins[0].color in fill(0) and spec.bins[0].color in fill(3)
    assert "url(#" in fill(1) and fill(1) == fill(2)
    assert spec.bins[1].color in fill(4) and spec.bins[-1].color in fill(5)
    with pytest.raises(ValueError, match="81 province codes"):
        spec_for([*rows[:-1], {"ibbs3": "TR"}])
