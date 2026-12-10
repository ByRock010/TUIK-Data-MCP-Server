"""Editable evidence and source tables from a validated report bundle."""

import re
import zipfile
from datetime import UTC
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.drawing.image import Image
from openpyxl.styles import Font, PatternFill

from tuik_mcp.models.report import Report
from tuik_mcp.reports.render import LABELS
from tuik_mcp.reports.templates import TEXT
from tuik_mcp.reports.theme import INSTITUTIONAL_ACCENT, logo_box, report_theme
from tuik_mcp.workbooks import cell_value, excel_number, sheet_table, value_format

LABEL = {
    "tr": (
        ("Bülten", "Kanıt", "Kaynaklar"),
        (
            "Gösterge",
            "Dönem",
            "Referans dönem",
            "Hesaplama aralığı",
            "Eşit dönemler",
            "Sıklık",
            "Birim",
            "Değer",
            "Tam değer",
            "Durum",
            "Endeks bazı",
            "Mevsim etkisi",
            "Takvim etkisi",
            "Kanıt kimliği",
            "Kaynak kimliği",
            "Girdi kimlikleri",
        ),
        ("Kaynak kimliği", "Resmî kaynak", "Anlık görüntü", "Yayım", "Erişim", "Tarif"),
    ),
    "en": (
        ("Brief", "Evidence", "Sources"),
        (
            "Indicator",
            "Period",
            "Reference period",
            "Calculation window",
            "Tied periods",
            "Frequency",
            "Unit",
            "Value",
            "Exact value",
            "Status",
            "Index base",
            "Seasonal adjustment",
            "Calendar adjustment",
            "Evidence ID",
            "Resource ID",
            "Input IDs",
        ),
        ("Resource ID", "Official source", "Snapshot", "Released", "Retrieved", "Recipe"),
    ),
}
EVIDENCE_WIDTHS = (45, 14, 16, 20, 24, 12, 25, 17, 17, 15, 14, 18, 18, 36, 44, 55)
# Columns of the editable value and its exact text in the Evidence sheet (1-based).
VALUE_COLUMN = 8
SOURCE_WIDTHS = (45, 65, 76, 16, 26, 36)


def window(evidence) -> str | None:
    if evidence.period_from and evidence.period_to:
        return f"{evidence.period_from}–{evidence.period_to}"
    return None


def evidence_rows(report: Report):
    """One row per value, with the periods that define it.

    A change keeps its reference period, an extremum its search window and every
    tied result period, and a series point the window it was drawn from.
    """
    for evidence in report.evidence:
        span = window(evidence)
        if evidence.kind == "series":
            selected = ((p.period, None, None, p.value, p.status, p.id) for p in evidence.points)
        else:
            ties = " ".join(evidence.periods) or None
            # An extremum has no single target period; its first tied period is the result.
            period = evidence.period or (evidence.periods[0] if evidence.periods else None)
            selected = [
                (
                    period,
                    evidence.reference_period,
                    ties,
                    evidence.value,
                    evidence.status,
                    evidence.id,
                )
            ]
        for period, reference, ties, value, status, ident in selected:
            yield (
                (
                    evidence.label,
                    period,
                    reference,
                    span,
                    ties,
                    evidence.frequency,
                    evidence.unit_label or evidence.unit.kind,
                    excel_number(Decimal(value), evidence.unit.kind) if value is not None else None,
                    value,
                    status,
                    evidence.unit.base_period,
                    evidence.adjustment.seasonal,
                    evidence.adjustment.calendar,
                    ident,
                    evidence.source.resource_id,
                    # A cell holding "" reads back as blank, so no inputs is None too.
                    (" ".join(evidence.inputs) or None) if evidence.derived else None,
                ),
                evidence.unit.kind,
            )


def render_xlsx(document: bytes) -> bytes:
    if len(document) > 2 * 1024 * 1024:
        raise ValueError("report.json exceeds the workbook input limit")
    report = Report.model_validate_json(document)
    if report.status == "rejected" or not report.inline_complete:
        raise ValueError("Workbook rendering requires a complete validated report")

    names, evidence_headers, source_headers = LABEL[report.language]
    labels = LABELS[report.language]
    theme = report_theme(report)
    institutional = theme is not None and theme.preset == "institutional"
    accent, font = (INSTITUTIONAL_ACCENT, "Arial") if institutional else ("24536A", "Calibri")
    workbook = Workbook()
    brief = workbook.active
    brief.title = names[0]
    brief.sheet_view.showGridLines = False
    brief.sheet_properties.tabColor = accent
    brief.column_dimensions["A"].width = 108
    brief.print_options.horizontalCentered = True
    title = cell_value(brief, 1, 1, report.title)
    title.font = Font(name=font, size=22 if institutional else 20, bold=True, color=accent)
    cell_value(
        brief,
        2,
        1,
        f"{report.report_id} · {labels['status'][report.status]}",
    )
    offset = 3
    if theme is not None and theme.header:
        cell_value(brief, offset, 1, theme.header).font = Font(name=font, size=12, color=accent)
        brief.oddHeader.center.text = theme.header.replace("&", "&&")
        offset += 1
    logo = theme.logo_bytes() if theme is not None else None
    if logo is not None:
        item = Image(BytesIO(logo))
        item.width, item.height = logo_box(logo, 140, 40)
        brief.add_image(item, f"A{offset}")
        offset += 3
    if report.status == "draft":
        banner = cell_value(brief, offset, 1, TEXT[report.language]["unverified"])
        banner.font = Font(name=font, bold=True, color="9C2F2B")
        offset += 1
    for section in report.sections:
        if not section.findings and not section.items:
            continue
        cell_value(brief, offset, 1, section.title).font = Font(name=font, bold=True, color=accent)
        offset += 1
        for finding in section.findings:
            marker = (
                TEXT[report.language]["unverified"] + " · "
                if finding.status == "unverified"
                else ""
            )
            cell_value(brief, offset, 1, marker + finding.text)
            offset += 1
        for line in section.items:
            cell_value(brief, offset, 1, line)
            offset += 1

    evidence = workbook.create_sheet(names[1])
    rows = list(evidence_rows(report))
    sheet_table(
        evidence,
        "ReportEvidence",
        list(zip(evidence_headers, EVIDENCE_WIDTHS, strict=True)),
        (values for values, _ in rows),
    )
    for row, (_, unit) in enumerate(rows, 2):
        evidence.cell(row, VALUE_COLUMN).number_format = value_format(unit)

    sources = workbook.create_sheet(names[2])
    records = {
        (item.source.resource_id, item.source.snapshot_id): item.source for item in report.evidence
    }
    source_rows = [
        (
            item.resource_id,
            item.source_url,
            item.snapshot_id,
            item.publication_date,
            item.retrieved_at.isoformat(),
            f"{item.recipe_id} v{item.recipe_version}",
        )
        for item in records.values()
    ]
    sheet_table(
        sources, "ReportSources", list(zip(source_headers, SOURCE_WIDTHS, strict=True)), source_rows
    )
    for sheet in (evidence, sources):
        sheet.sheet_properties.tabColor = accent
        for cell in sheet[1]:
            cell.font = Font(name=font, bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=accent)

    output = BytesIO()
    workbook.save(output)
    # Fixed timestamps: the same report renders the same workbook, dated by its sources.
    stamp = report.timeline.retrieved_to.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    content = stable_zip(output.getvalue(), stamp)
    if len(content) > 4 * 1024 * 1024:
        raise ValueError("Workbook exceeds its output limit")
    verify_xlsx(content, names, rows, source_rows)
    return content


CORE_DATES = re.compile(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:)")


def stable_zip(content: bytes, stamp: str) -> bytes:
    """The same package with fixed zip entry dates and the report's time as its dates."""
    source = zipfile.ZipFile(BytesIO(content))
    output = BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
        for entry in source.infolist():
            data = source.read(entry.filename)
            if entry.filename == "docProps/core.xml":
                data = CORE_DATES.sub(rb"\g<1>" + stamp.encode() + rb"\g<2>", data)
            info = zipfile.ZipInfo(entry.filename, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            target.writestr(info, data)
    return output.getvalue()


def verify_xlsx(content, names, rows, source_rows):
    workbook = load_workbook(BytesIO(content), read_only=True)
    try:
        saved = list(workbook[names[1]].iter_rows(min_row=2, values_only=True))
        if len(saved) != len(rows):
            raise ValueError("Workbook evidence rows differ from report.json")
        for row, (expected, _) in zip(saved, rows, strict=True):
            # XLSX numeric cells have limited binary precision. The exact text follows them.
            value = VALUE_COLUMN - 1
            if row[:value] != expected[:value] or row[value + 1 :] != expected[value + 1 :]:
                raise ValueError("Workbook evidence differs from report.json")
            if expected[value] is None:
                if row[value] is not None:
                    raise ValueError("Workbook turned missing evidence into a number")
            elif row[value] is None or format(row[value], ".15g") != format(
                expected[value], ".15g"
            ):
                raise ValueError("Workbook changed an evidence value")
        if list(workbook[names[2]].iter_rows(min_row=2, values_only=True)) != source_rows:
            raise ValueError("Workbook sources differ from report.json")
    finally:
        workbook.close()
