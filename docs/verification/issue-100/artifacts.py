"""Offline file acceptance for the report outputs of the first release slice (#100).

Builds one recorded-fixture briefing in Turkish and English with every report
renderer, then checks each saved file independently of the renderer's own
read-back: the manifest hash, that the file opens, that its values equal
`report.json`, that the requested elements stay editable, and basic layout
facts. With `--render`, LibreOffice converts the PowerPoint and Word files to
PDF and `pdftoppm` writes page images for the visual review.

Run from a checkout with the report extras installed:

    PYTHONPATH=src:tests python docs/verification/issue-100/artifacts.py OUTPUT [--render]

This is not a model or client run, and it makes no live TÜİK request.
"""

import argparse
import asyncio
import hashlib
import io
import json
import re
import shutil
import subprocess
from itertools import pairwise
from pathlib import Path

from test_observations import labour_catalog
from test_report_pptx import briefing
from test_reports import DATA

from tuik_mcp.artifacts import MANIFEST
from tuik_mcp.config import ALLOWED_HOSTS
from tuik_mcp.models.report import Report
from tuik_mcp.reports.templates import short_id, status_label
from tuik_mcp.server import respond

FORMATS = {"pptx": "report.pptx", "docx": "report.docx", "pdf": "report.pdf"}
SPACE = re.compile(r"\s+")


def flat(text: str) -> str:
    return SPACE.sub(" ", text or "").strip()


def table_rows(report: Report) -> list[list[str]]:
    """The table cells every renderer shows for report.json's rows.

    Status is the reader-facing label and the ID its table-length form; the full ID
    stays in evidence.csv and the workbook."""
    rows = []
    for section in report.sections:
        if section.table is not None:
            rows += [
                [
                    r.label,
                    r.period or "",
                    r.value or "",
                    status_label(r.status, report.language),
                    short_id(r.id),
                ]
                for r in section.table.rows
            ]
    return rows


def check_pptx(content: bytes, report: Report) -> dict:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(content))
    tables, charts, sizes = [], [], []
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_table:
                tables += [[c.text for c in row.cells] for row in list(shape.table.rows)[1:]]
            if shape.has_chart:
                chart = shape.chart
                charts.append(
                    {
                        "type": str(chart.chart_type),
                        "series": len(list(chart.plots[0].series)),
                        "embedded_data": chart.part.chart_workbook.xlsx_part is not None,
                    }
                )
            frames = [shape.text_frame] if shape.has_text_frame else []
            if shape.has_table:
                frames += [cell.text_frame for row in shape.table.rows for cell in row.cells]
            for frame in frames:
                sizes += [r.font.size.pt for p in frame.paragraphs for r in p.runs if r.font.size]
    assert tables == table_rows(report), "PowerPoint table cells differ from report.json"
    assert charts and all(c["embedded_data"] for c in charts), "A chart is not native"
    notes = [
        slide.has_notes_slide and bool(slide.notes_slide.notes_text_frame.text.strip())
        for slide in prs.slides
    ]
    assert all(notes), "A slide has no speaker notes"
    assert sizes and min(sizes) >= 12, f"Text below 12 pt: {min(sizes)}"
    return {
        "slides": len(prs.slides),
        "table_rows": len(tables),
        "native_charts": charts,
        "minimum_font_pt": min(sizes),
        "speaker_notes": sum(notes),
    }


def check_docx(content: bytes, report: Report) -> dict:
    from docx import Document
    from docx.oxml.ns import qn

    document = Document(io.BytesIO(content))
    headings = [p.text for p in document.paragraphs if p.style.name == "Heading 1"]
    assert headings == [s.title for s in report.sections], "Word headings differ"
    tables = [[[c.text for c in row.cells] for row in t.rows] for t in document.tables]
    assert tables[0][1:] == table_rows(report), "Word table cells differ from report.json"
    repeated = all(t.rows[0]._tr.trPr.find(qn("w:tblHeader")) is not None for t in document.tables)
    links = [r.target_ref for r in document.part.rels.values() if r.is_external]
    hosts = {re.sub(r"^https://([^/]+)/.*$", r"\1", url) for url in links}
    assert hosts <= ALLOWED_HOSTS, f"Unofficial link host: {hosts - ALLOWED_HOSTS}"
    return {
        "headings": len(headings),
        "tables": len(tables),
        "header_rows_repeat": repeated,
        "pictures": len(document.inline_shapes),
        "official_links": len(links),
    }


def words(cell: str | None) -> str:
    return " ".join((cell or "").split())


def tight(cell: str | None) -> str:
    """A cell whose token wrapped mid-word (an ID or a period range)."""
    return "".join((cell or "").split())


PDF_FOOTER_HEIGHT = 43


def pdf_rows(pdf, columns: list[str]) -> list[list[str]]:
    """Use the shaded KPI header and full-width row rules to locate cells."""
    rows = []
    for page in pdf.pages:
        headers = [rect for rect in page.rects if rect["width"] > page.width / 2]
        for rect in headers:
            left, right = rect["x0"], rect["x1"]
            header = page.crop((left, rect["top"], right, rect["bottom"])).extract_words()
            if [word["text"] for word in header] != list(columns):
                continue
            # The header and body share the same left padding. Repeated words
            # in labels and chart ticks below the table must not create columns.
            padding = header[0]["x0"] - left
            edges = [word["x0"] - padding for word in header] + [right]
            top = rect["bottom"]
            end = min(
                (r["top"] for r in headers if r["top"] > top),
                default=page.height - PDF_FOOTER_HEIGHT,
            )
            rules = sorted(
                line["top"]
                for line in page.lines
                if top + 0.5 < line["top"] < end
                and abs(line["x0"] - left) < 0.5
                and abs(line["x1"] - right) < 0.5
                and line["height"] < 0.5
            )
            for bottom in rules:
                rows.append(
                    [page.crop((x0, top, x1, bottom)).extract_text() for x0, x1 in pairwise(edges)]
                )
                top = bottom
    return rows


def check_pdf(content: bytes, report: Report) -> dict:
    import pdfplumber

    columns = next(s.table.columns for s in report.sections if s.table is not None)
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        pages = len(pdf.pages)
        for number, page in enumerate(pdf.pages, 1):
            footer = page.crop((0, page.height - PDF_FOOTER_HEIGHT, page.width, page.height))
            tokens = (footer.extract_text() or "").split()
            assert [token for token in tokens if token.startswith("rpt:")] == [report.report_id], (
                f"PDF report ID differs or is missing on page {number}"
            )
        links = [
            link.get("uri")
            for page in pdf.pages
            for link in (page.hyperlinks or [])
            if link.get("uri")
        ]
        rows = pdf_rows(pdf, columns)
    expected = table_rows(report)
    assert len(rows) == len(expected), f"PDF table has {len(rows)} rows, not {len(expected)}"
    # Each value is checked in its own row, tied to its evidence ID, label and period:
    # a page-wide search would pass a wrong cell whose value appears elsewhere.
    for cells, (label, period, value, status, ident) in zip(rows, expected, strict=True):
        assert tight(cells[4]).endswith(ident), f"PDF row for {ident} is out of place"
        assert words(cells[0]) == label, f"PDF label differs for {ident}"
        assert tight(cells[1]) == tight(period), f"PDF period differs for {ident}"
        assert words(cells[2]) == value, f"PDF value differs for {ident}: {words(cells[2])}"
        assert words(cells[3]).startswith(status), f"PDF status differs for {ident}"
    return {
        "pages": pages,
        "table_rows": len(rows),
        "report_id_shown": True,
        "links": len(links),
    }


CHECKS = {"pptx": check_pptx, "docx": check_docx, "pdf": check_pdf}


async def build(language: str, store: Path) -> dict:
    http, catalog = labour_catalog(DATA, artifact_dir=str(store))
    try:
        payload = await respond(catalog.report(briefing(language), pptx=True, docx=True, pdf=True))
        assert payload["status"] == "ok", payload
        artifact_id = payload["artifact"]["artifact_id"]
        files = {}
        for name in ["report.json", *FORMATS.values(), MANIFEST]:
            content, _ = catalog.artifacts.read(artifact_id, name)
            files[name] = content
        return {"artifact_id": artifact_id, "files": files}
    finally:
        await catalog.close()
        await http.close()


def render(path: Path, output: Path) -> dict:
    """LibreOffice → PDF → PNG pages, for the human visual review."""
    soffice, pdftoppm = shutil.which("soffice"), shutil.which("pdftoppm")
    if not soffice or not pdftoppm:
        return {"rendered": False, "reason": "soffice or pdftoppm not installed"}
    source = path
    if path.suffix != ".pdf":
        subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(output), str(path)],
            check=True,
            capture_output=True,
            timeout=180,
        )
        source = output / (path.stem + ".pdf")
    prefix = output / f"{path.stem}-{path.suffix[1:]}"
    subprocess.run(
        [pdftoppm, "-r", "60", "-png", str(source), str(prefix)], check=True, timeout=180
    )
    pages = sorted(output.glob(f"{prefix.name}-*.png"))
    return {"rendered": True, "page_images": [p.name for p in pages]}


async def accept(output: Path, *, visual: bool = False) -> dict:
    output.mkdir(parents=True, exist_ok=False)
    results = {}
    for language in ("tr", "en"):
        built = await build(language, output / f"store-{language}")
        report = Report.model_validate_json(built["files"]["report.json"])
        manifest = json.loads(built["files"][MANIFEST])
        hashes = {f["name"]: f["sha256"] for f in manifest["files"]}
        entry = {"artifact_id": built["artifact_id"], "report_id": report.report_id, "files": {}}
        for kind, name in FORMATS.items():
            content = built["files"][name]
            digest = hashlib.sha256(content).hexdigest()
            assert hashes[name] == digest, f"{name} differs from its manifest hash"
            path = output / f"{language}-{name}"
            path.write_bytes(content)
            result = {"sha256": digest, "bytes": len(content), **CHECKS[kind](content, report)}
            if visual:
                result["visual"] = render(path, output)
            entry["files"][name] = result
        results[language] = entry
    (output / "acceptance.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New, local output directory")
    parser.add_argument("--render", action="store_true", help="Also write page images")
    args = parser.parse_args()
    print(json.dumps(asyncio.run(accept(args.output, visual=args.render)), indent=2))
