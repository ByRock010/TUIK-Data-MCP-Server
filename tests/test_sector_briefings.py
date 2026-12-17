import base64
import hashlib
import importlib.util
import json
import re
import time
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import get_args

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from openpyxl import load_workbook
from PIL import Image
from pydantic import ValidationError
from test_observations import labour_catalog
from test_reports import DATA, calculation, observation, read, report_spec, summary

from tuik_mcp.models.report import Report, ReportTheme
from tuik_mcp.public_http import create_public_app
from tuik_mcp.reports.sectors import PINS, Sector, sector_spec
from tuik_mcp.reports.xlsx import render_xlsx
from tuik_mcp.server import respond

ROOT = Path(__file__).parents[1]


@pytest.fixture
def replay_module():
    spec = importlib.util.spec_from_file_location(
        "replay_sector_briefing", ROOT / "scripts/replay_sector_briefing.py"
    )
    replay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replay)
    return replay


@pytest.mark.parametrize("sector", get_args(Sector))
def test_sector_presets_pin_the_same_evidence_in_both_languages(sector):
    tr = sector_spec(sector, "tr", "publication")
    en = sector_spec(sector, "en", "institutional")
    assert tr.title != en.title
    assert [e.model_dump(exclude={"label"}) for e in tr.evidence] == [
        e.model_dump(exclude={"label"}) for e in en.evidence
    ]
    assert len({e.resource_id for e in tr.evidence}) >= 2
    assert all(e.snapshot_id.startswith("sha256:") for e in tr.evidence)


def test_local_policy_values_name_their_province_in_both_languages():
    # Shared on its own, a workbook row or chart line must still say it is the province.
    for language, word in (("tr", "Ankara ili"), ("en", "Ankara province")):
        spec = sector_spec("local_policy", language, "publication")
        assert word in spec.title
        assert spec.evidence and all(word in item.label for item in spec.evidence)


def png(size):
    output = BytesIO()
    Image.new("RGBA", size, "#37527A").save(output, format="PNG")
    return base64.b64encode(output.getvalue()).decode("ascii")


def test_theme_rejects_uncontrolled_assets_and_normalizes_small_png():
    for config in (
        {"logo_png": "https://example.org/logo.png"},
        {"logo_png": png((161, 64))},
        {"logo_png": "YQ=="},
        {"font": "/tmp/my-font.ttf"},
        {"header": "Inflation 5%"},
    ):
        with pytest.raises(ValidationError):
            ReportTheme.model_validate(config)
    theme = ReportTheme(header="Research", logo_png=png((64, 24)))
    assert (
        ReportTheme.model_validate_json(theme.model_dump_json()).logo_bytes() == theme.logo_bytes()
    )


async def test_report_xlsx_reads_the_same_report_with_editable_values(tmp_path):
    http, catalog = labour_catalog(DATA, artifact_dir=str(tmp_path))
    spec = report_spec(
        summary({"evidence": ["rate", "gap"]}),
        theme={"preset": "institutional", "header": "Research & Trade", "logo_png": png((64, 24))},
        language="en",
    )
    try:
        payload = await respond(catalog.report(spec, xlsx=True))
    finally:
        await http.close()
    assert payload["status"] == "ok", payload
    canonical = Report.model_validate_json(read(payload, "report.json", tmp_path))
    workbook = load_workbook(BytesIO(read(payload, "report.xlsx", tmp_path)))
    brief, sheet, sources = workbook.worksheets
    assert brief["A3"].value == "Research & Trade" and len(brief._images) == 1
    assert sheet["A1"].fill.fgColor.rgb.endswith("37527A")
    assert sheet["H2"].value == 0.08 and sheet["I2"].value == canonical.evidence[0].value
    assert sheet["H3"].value == -0.6 and "pp" in sheet["H3"].number_format
    assert sources["C2"].value == canonical.evidence[0].source.snapshot_id
    # Readers get the data browser page; the export the portal blocks outside a browser
    # stays in file_url.
    source = canonical.evidence[0].source
    assert source.source_url.startswith("https://databrowser2.tuik.gov.tr/#/tr/tuik/TR,")
    assert source.file_url.endswith("/file/csv")
    assert sources["B2"].value == source.source_url

    # Dated by its sources, not by the render: the same report.json gives the same bytes.
    stamp = canonical.timeline.retrieved_to.replace(tzinfo=None, microsecond=0)
    assert workbook.properties.created == workbook.properties.modified == stamp
    report_json = read(payload, "report.json", tmp_path)
    first = render_xlsx(report_json)
    time.sleep(1.1)
    assert render_xlsx(report_json) == first == read(payload, "report.xlsx", tmp_path)

    # Every value keeps the periods that define it, as report.json records them.
    header = [cell.value for cell in sheet[1]]
    assert header[1:5] == ["Period", "Reference period", "Calculation window", "Tied periods"]
    rows = {
        row[header.index("Evidence ID")]: row
        for row in sheet.iter_rows(min_row=2, values_only=True)
    }
    by_key = {item.key: item for item in canonical.evidence}
    gap, peak = by_key["gap"], by_key["peak"]
    assert rows[gap.id][1:5] == ("2026-03", "2025-03", None, None)
    assert peak.period is None and peak.periods == ["2025-01"]
    assert rows[peak.id][1:5] == ("2025-01", None, "2025-01–2026-03", "2025-01")
    trend = [row for row in rows.values() if row[0] == by_key["trend"].label and row[1]]
    assert trend and all(row[3] == "2025-01–2026-03" and row[2] is None for row in trend)


async def test_a_missing_calculation_exports_as_blank_cells(tmp_path):
    # An extremum over months with no observations is missing and has no inputs.
    empty = calculation(
        "empty", "extrema", extremum="max", period_from="2026-04", period_to="2026-05"
    )
    spec = report_spec(
        summary({"evidence": ["rate"]}),
        evidence=[observation("rate", "2026-03"), empty],
        language="en",
    )
    http, catalog = labour_catalog(DATA, artifact_dir=str(tmp_path))
    try:
        payload = await respond(catalog.report(spec, xlsx=True))
    finally:
        await http.close()
    assert payload["status"] == "ok", payload
    canonical = Report.model_validate_json(read(payload, "report.json", tmp_path))
    missing = next(item for item in canonical.evidence if item.key == "empty")
    assert missing.status == "missing" and missing.inputs == [] and missing.value is None
    sheet = load_workbook(BytesIO(read(payload, "report.xlsx", tmp_path))).worksheets[1]
    header = [cell.value for cell in sheet[1]]
    status = header.index("Status")
    (row,) = [r for r in sheet.iter_rows(min_row=2, values_only=True) if r[status] == "missing"]
    assert row[header.index("Calculation window")] == "2026-04–2026-05"
    for column in ("Value", "Exact value", "Input IDs"):
        assert row[header.index(column)] is None


async def test_all_sector_formats_are_saved_in_one_manifest(tmp_path):
    pytest.importorskip("pptx")
    pytest.importorskip("reportlab")
    http, catalog = labour_catalog(DATA, artifact_dir=str(tmp_path))
    spec = report_spec(
        summary({"evidence": ["rate", "gap"]}),
        theme={"preset": "institutional", "header": "Research", "logo_png": png((64, 24))},
    )
    try:
        payload = await respond(catalog.report(spec, xlsx=True, pdf=True, pptx=True))
    finally:
        await http.close()
    assert payload["status"] == "ok", payload
    assert {"report.json", "report.xlsx", "report.pdf", "report.pptx"} <= {
        f["name"] for f in payload["artifact"]["files"]
    }


async def test_report_theme_cannot_add_an_unbound_directional_claim(tmp_path):
    http, catalog = labour_catalog(DATA, artifact_dir=str(tmp_path))
    spec = report_spec(
        summary({"evidence": ["rate"]}),
        theme={"header": "Unemployment rose"},
        language="en",
    )
    try:
        payload = await respond(catalog.report(spec, xlsx=True))
    finally:
        await http.close()
    assert payload["status"] == "rejected", payload
    assert any(problem.startswith("theme.header:") for problem in payload["problems"])
    assert payload["artifact"] is None


async def test_public_sector_briefing_delivers_all_formats(tmp_path, replay_module):
    pytest.importorskip("pptx")
    pytest.importorskip("reportlab")
    origin = "https://public.example.test"
    transport = replay_module.Replay()
    app = create_public_app(origin, upstream_transport=transport, artifact_dir=tmp_path)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http,
        streamable_http_client(f"{origin}/mcp", http_client=http) as (receive, send, _),
        ClientSession(receive, send) as session,
    ):
        await session.initialize()
        prompts = await session.list_prompts()
        assert {prompt.name for prompt in prompts.prompts} == {"sector_briefing"}
        prompt = await session.get_prompt("sector_briefing", {"sector": "local_policy"})
        assert transport.served is None
        (message,) = prompt.messages
        arguments = json.loads(message.content.text.split("\n\n", 2)[-1])
        result = await session.call_tool("build_tuik_report", arguments)
        report = result.structuredContent
        assert report["status"] == "ok", result

        manifest_uri = report["artifact"]["manifest_uri"]
        (content,) = (await session.read_resource(manifest_uri)).contents
        manifest = json.loads(content.text)
        files = {item["name"]: item for item in manifest["files"]}
        for name, signature in (
            ("report.xlsx", b"PK\x03\x04"),
            ("report.pptx", b"PK\x03\x04"),
            ("report.pdf", b"%PDF-"),
        ):
            item = files[name]
            (content,) = (await session.read_resource(item["uri"])).contents
            downloaded = base64.b64decode(content.blob)
            assert downloaded.startswith(signature)
            assert hashlib.sha256(downloaded).hexdigest() == item["sha256"]
    assert not transport.unknown


async def test_every_pinned_example_replays_from_the_retained_sources(tmp_path, replay_module):
    # A clean checkout reproduces all three files after TÜİK republishes a pinned file.
    pytest.importorskip("pptx")
    pytest.importorskip("reportlab")
    transport = replay_module.Replay()
    selected = replay_module.examples("all", "all")
    results = await replay_module.build(transport, tmp_path, selected)
    assert not transport.unknown and replay_module.complete(results), results
    values = {(r["sector"], r["language"]): r["values"] for r in results}
    assert values["finance", "tr"] == {
        "cpi": "140,77",
        "inflation": "%29,77",
        "unemployment": "%8,30",
        "rate_gap": "-0,10 yüzde puan",
    }
    assert values["manufacturing", "en"] == {
        "industry_change": "2.59%",
        "industry_contribution": "2.28 percentage points",
        "trade": "120.73",
    }
    assert values["local_policy", "tr"] == {"population": "2.911.853 kişi", "dependency": "%40,47"}
    # The retained bytes are the pinned snapshots, so the pins and the fixtures move together.
    recorded = {item["sha256"]: item["retrieved_at"] for item in transport.exchanges.values()}
    assert set(PINS.values()) <= set(recorded)
    # Provenance keeps when TÜİK served each file, not when the replay ran.
    for result in results:
        report = json.loads(
            (tmp_path / f"{result['sector']}-{result['language']}-report.json").read_bytes()
        )
        times = []
        for item in report["evidence"]:
            digest = item["source"]["snapshot_id"].removeprefix("sha256:")
            retrieved = datetime.fromisoformat(item["source"]["retrieved_at"])
            assert retrieved == datetime.fromisoformat(recorded[digest]), item["key"]
            times.append(retrieved)
        assert datetime.fromisoformat(report["retrieved_at"]) == max(times)
        assert report["timeline"]["retrieved_to"] == report["retrieved_at"]
        replayed = datetime.fromisoformat(result["replayed_at"])
        assert max(times) < replayed and result["retrieved_at"] == report["retrieved_at"]


async def test_turkish_local_policy_report_reads_cleanly(tmp_path, replay_module):
    # Review of the municipal briefing: no English working text, readable times and no
    # seasonal-adjustment caveat on annual values.
    pytest.importorskip("pptx")
    pytest.importorskip("reportlab")
    transport = replay_module.Replay()
    selected = replay_module.examples("local_policy", "tr")
    results = await replay_module.build(transport, tmp_path, selected)
    assert not transport.unknown and replay_module.complete(results), results
    report = json.loads((tmp_path / "local_policy-tr-report.json").read_bytes())
    sections = {section["kind"]: section for section in report["sections"]}
    text = report["limitations"] + sections["sources"]["items"]
    assert not any("mevsim" in line or "takvim" in line for line in report["limitations"])
    english = ("Only the cells", "Province codes", "Age dependency", "is `Toplam`")
    assert not any(word in line for line in text for word in english), text
    assert not any(re.search(r"\d{2}:\d{2}:\d{2}\.\d{6}", line) for line in text), text
    assert any(line.startswith("İl kodları, ") or "İl kodları" in line for line in text)
    # report.json keeps machine values; readers see labels.
    assert {row["status"] for row in sections["table"]["table"]["rows"]} == {"valid"}


def test_sector_labels_name_what_each_value_is():
    # Field review: the gap row shared the level's label and the population is male only.
    for language, gap, title in (
        ("tr", "İşsizlik oranının yıllık farkı", "Ankara ili erkek nüfusu ve yaş bağımlılığı"),
        (
            "en",
            "Year-on-year change in the unemployment rate",
            "Ankara province male population and age dependency",
        ),
    ):
        finance = {e.key: e.label for e in sector_spec("finance", language, "publication").evidence}
        assert finance["rate_gap"] == gap != finance["unemployment"]
        assert sector_spec("local_policy", language, "publication").title == title
