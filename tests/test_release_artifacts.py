"""Offline file acceptance for the first release slice (#100) runs in CI."""

import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("pptx")
pytest.importorskip("docx")
pytest.importorskip("reportlab")

SCRIPT = Path(__file__).resolve().parents[1] / "docs/verification/issue-100/artifacts.py"


def harness():
    spec = importlib.util.spec_from_file_location("issue_100_artifacts", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


async def test_every_report_file_opens_and_agrees_with_report_json(tmp_path):
    output = tmp_path / "acceptance"
    results = await harness().accept(output)
    assert json.loads((output / "acceptance.json").read_text()) == results
    for language in ("tr", "en"):
        files = results[language]["files"]
        deck, brief, pdf = files["report.pptx"], files["report.docx"], files["report.pdf"]
        assert deck["slides"] == 6 and deck["table_rows"] == 5 and deck["minimum_font_pt"] >= 12
        assert all(chart["embedded_data"] for chart in deck["native_charts"])
        assert brief["header_rows_repeat"] and brief["official_links"] >= 1
        assert deck["speaker_notes"] == deck["slides"]
        assert pdf["table_rows"] == 5 and pdf["pages"] >= 1 and pdf["report_id_shown"]


async def test_a_changed_pdf_cell_or_a_regressed_deck_is_refused(tmp_path):
    from pptx import Presentation
    from pptx.util import Pt

    from tuik_mcp.models.report import Report
    from tuik_mcp.reports.pdf import render_pdf

    module = harness()
    built = await module.build("en", tmp_path / "store")
    report = Report.model_validate_json(built["files"]["report.json"])
    module.check_pdf(built["files"]["report.pdf"], report)
    module.check_pptx(built["files"]["report.pptx"], report)

    draft = report.model_copy(update={"status": "draft"})
    assert module.check_pdf(render_pdf(draft.model_dump_json().encode()), draft)["report_id_shown"]

    # A PDF for a different report cannot be paired with this report.json.
    for other_id in ("rpt:0000000000000000", report.report_id + "f"):
        wrong_id = report.model_copy(update={"report_id": other_id})
        with pytest.raises(AssertionError, match="PDF report ID differs or is missing"):
            module.check_pdf(render_pdf(wrong_id.model_dump_json().encode()), report)

    # A KPI cell changed while the same value still appears in the summary text.
    document = json.loads(built["files"]["report.json"])
    table = next(s["table"] for s in document["sections"] if s["table"])
    table["rows"][0]["value"] = "999999.99%"
    changed = render_pdf(json.dumps(document).encode())
    with pytest.raises(AssertionError, match="PDF value differs"):
        module.check_pdf(changed, report)

    def deck(edit):
        prs = Presentation(io.BytesIO(built["files"]["report.pptx"]))
        edit(prs)
        output = io.BytesIO()
        prs.save(output)
        return output.getvalue()

    def no_notes(prs):
        for slide in prs.slides:
            slide.notes_slide.notes_text_frame.text = ""

    def small_cell(prs):
        shape = next(s for slide in prs.slides for s in slide.shapes if s.has_table)
        shape.table.cell(1, 2).text_frame.paragraphs[0].runs[0].font.size = Pt(6)

    for edit, message in ((no_notes, "speaker notes"), (small_cell, "below 12 pt")):
        with pytest.raises(AssertionError, match=message):
            module.check_pptx(deck(edit), report)


@pytest.mark.parametrize("count", [1, 4])
async def test_pdf_table_keeps_repeated_label_words_separate_from_the_chart(tmp_path, count):
    from tuik_mcp.models.report import Report
    from tuik_mcp.reports.pdf import render_pdf

    module = harness()
    built = await module.build("en", tmp_path / "store")
    document = json.loads(built["files"]["report.json"])
    table = next(s["table"] for s in document["sections"] if s["table"])
    table["rows"] = table["rows"][:count]
    # A short table can lose a column. Repeated labels can add a spurious sixth one.
    for index, row in enumerate(table["rows"]):
        row["label"] = f"Annual CPI change {index}"
    report = Report.model_validate(document)
    content = render_pdf(report.model_dump_json().encode())
    assert module.check_pdf(content, report)["table_rows"] == count
