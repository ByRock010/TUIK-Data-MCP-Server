"""Theme defaults shared by the workbook, presentation and PDF renderers."""

from io import BytesIO

from tuik_mcp.models.report import Report

INSTITUTIONAL_ACCENT = "37527A"


def report_theme(report: Report):
    return report.spec.theme if report.spec is not None else None


def logo_box(content: bytes, max_width: float, max_height: float) -> tuple[float, float]:
    from PIL import Image

    with Image.open(BytesIO(content)) as image:
        scale = min(max_width / image.width, max_height / image.height)
        return image.width * scale, image.height * scale
