import base64
from io import BytesIO
from typing import get_args

import pytest
from openpyxl import load_workbook
from PIL import Image
from pydantic import ValidationError
from test_observations import labour_catalog
from test_reports import DATA, read, report_spec, summary

from tuik_mcp.models.report import Report, ReportTheme
from tuik_mcp.reports.sectors import Sector, sector_spec
from tuik_mcp.server import respond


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
    assert sheet["E2"].value == 0.08 and sheet["F2"].value == canonical.evidence[0].value
    assert sheet["E3"].value == -0.6 and "pp" in sheet["E3"].number_format
    assert sources["C2"].value == canonical.evidence[0].source.snapshot_id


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
