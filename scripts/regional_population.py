"""Save an audited annual province population comparison or 2025 choropleth from TÜİK."""

import argparse
import asyncio
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

from tuik_mcp.artifacts import ArtifactError, ArtifactInput, ArtifactStore, PendingFile
from tuik_mcp.clients.base import HttpClient, SourceError
from tuik_mcp.clients.tuik_portal import TuikPortal
from tuik_mcp.config import CLASSIFICATION, Settings
from tuik_mcp.models.common import now
from tuik_mcp.parsers.errors import ParseError
from tuik_mcp.parsers.limits import ParseLimits
from tuik_mcp.parsers.spreadsheet import Sheet, load_sheets
from tuik_mcp.province_map import YEAR as MAP_YEAR
from tuik_mcp.province_map import map_files
from tuik_mcp.services.calculations import csv_bytes
from tuik_mcp.services.files import finish_worker
from tuik_mcp.utils.normalization import turkish_casefold

AUDIT = Path(__file__).resolve().parents[1] / "docs/verification/issue-106/evidence-2026-11-23.json"
BULLETIN = "press:53899"
TITLE = "İllere göre il/ilçe merkezi, belde/köy nüfusu ve yıllık nüfus artış hızı"
CLASSIFICATION_URL = f"{CLASSIFICATION}/Classifications/ClassificationsSatir?surumId=164"
SHEET = "t1"
YEAR_COLUMNS = {2024: (1, "B"), 2025: (2, "C")}
PROVINCE_COUNT = 81
MAX_SOURCE_BYTES = 2 * 1024 * 1024


def json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def count_in(row, column: int, cell: str) -> int:
    value = row[column].number if len(row) > column else None
    if value is None or not value.is_integer() or value < 0:
        raise ValueError(f"Expected a published integer population in {cell}.")
    return int(value)


def province_rows(sheet: Sheet, year: int, region_by_label: dict[str, str]):
    column, letter = YEAR_COLUMNS[year]
    end = 5 + PROVINCE_COUNT
    if (
        len(sheet.rows) < end
        or [cell.number for cell in sheet.rows[3][1:3]] != list(YEAR_COLUMNS)
        or not sheet.rows[4]
        or sheet.rows[4][0].value != "Toplam-Total"
    ):
        raise ValueError("The workbook no longer matches the audited ADNKS table layout.")
    reference_cell = f"{SHEET}!{letter}5"
    reference_count = count_in(sheet.rows[4], column, reference_cell)
    national = {"code": "TR", "population": reference_count, "source_cell": reference_cell}
    rows = {}
    for number, row in enumerate(sheet.rows[5:end], start=6):
        province = row[0].value if row else None
        cell = f"{SHEET}!{letter}{number}"
        code = (
            region_by_label.get(turkish_casefold(province.strip()))
            if isinstance(province, str)
            else None
        )
        if code is None or code in rows:
            raise ValueError(f"Unmatched or duplicate province label in {SHEET}!A{number}.")
        rows[code] = {
            "ibbs3": code,
            "province": province,
            "population": count_in(row, column, cell),
            "status": "valid",
            "source_cell": cell,
        }
    if rows.keys() != set(region_by_label.values()):
        raise ValueError("The workbook does not cover all audited province codes.")
    if sum(row["population"] for row in rows.values()) != reference_count:
        raise ValueError("Province counts differ from the published national reference.")
    return rows, national


async def compare(
    year: int, codes: list[str], http: HttpClient, store: ArtifactStore, *, with_map: bool = False
):
    if with_map and (year != MAP_YEAR or codes):
        raise ValueError(
            "The map supports only annual 2025 ADNKS total resident population "
            "for all 81 İBBS level 3 provinces; omit --province."
        )
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    crosswalk = [
        {
            **{key: row[key] for key in ("ibbs3", "ibbs2", "official_label")},
            **({"hdx_adm1": f"TUR.{int(row['cip_province']):03}"} if with_map else {}),
        }
        for row in audit["crosswalk"]
    ]
    by_label = {turkish_casefold(row["official_label"]): row["ibbs3"] for row in crosswalk}
    allowed = set(by_label.values())
    if (
        len(crosswalk) != PROVINCE_COUNT
        or len(by_label) != len(allowed)
        or len(allowed) != PROVINCE_COUNT
    ):
        raise ValueError("The audited İBBS crosswalk must contain 81 distinct labels and codes.")
    if year not in YEAR_COLUMNS:
        raise ValueError("Only the audited annual periods 2024 and 2025 are supported.")
    if len(codes) > PROVINCE_COUNT or len(codes) != len(set(codes)):
        raise ValueError("Select at most 81 distinct İBBS level 3 province codes.")
    if unknown := set(codes) - allowed:
        raise ValueError(
            f"Unsupported İBBS level 3 province code selection {', '.join(sorted(unknown))}."
        )

    portal = TuikPortal(http)
    bulletin = await portal.press(BULLETIN)
    matches = [
        link for link in bulletin.download_links if link.title == TITLE and link.format == "xls"
    ]
    if len(matches) != 1 or not matches[0].resource_id:
        raise ValueError("The audited XLS attachment could not be identified.")
    body, link = await portal.download(matches[0])
    retrieved_at = now()
    digest = hashlib.sha256(body).hexdigest()
    if link.format != "xls" or digest != audit["inputs"]["population.xls"]["sha256"]:
        raise ValueError("The source snapshot changed. Review the new workbook before comparing.")
    limits = ParseLimits(max_sheets=4, max_cells=20_000)
    sheets = await finish_worker(load_sheets, body, "xls", limits)
    sheet = next((item for item in sheets if item.name == SHEET), None)
    if sheet is None:
        raise ValueError("The audited worksheet t1 is absent.")
    observations, national = province_rows(sheet, year, by_label)
    rows = [observations[code] for code in sorted(codes or allowed)]
    result = {
        "indicator": "ADNKS end-of-year resident population",
        "geography": "province",
        "code_system": "TÜİK İBBS level 3, edition 164",
        "frequency": "annual",
        "period": year,
        "unit": "persons",
        "source_url": bulletin.source_url,
        "publication_date": bulletin.publication_date,
        "retrieved_at": retrieved_at.isoformat(),
        "snapshot_id": f"sha256:{digest}",
        "rows": rows,
        "national_reference": national,
    }
    citation = f"TÜİK, {TITLE}. {bulletin.source_url}"
    transformations = ["Match audited province labels to İBBS level 3, edition 164."]
    inputs = [
        ArtifactInput(
            resource_id=link.resource_id,
            source_url=bulletin.source_url,
            file_url=link.source_url,
            format="xls",
            retrieved_at=retrieved_at,
            publication_date=bulletin.publication_date,
            sha256=digest,
            size=len(body),
            selection={"sheet": SHEET, "period": year, "ibbs3": [row["ibbs3"] for row in rows]},
        )
    ]
    files = [
        PendingFile(
            name="population.json",
            role="data",
            mime_type="application/json",
            content=json_bytes(result),
        ),
        PendingFile(
            name="population.csv",
            role="output",
            mime_type="text/csv",
            content=csv_bytes(
                [
                    "ibbs3",
                    "province",
                    "year",
                    "unit",
                    "population",
                    *(["status"] if with_map else []),
                    "source_cell",
                    "publication_date",
                    "snapshot_id",
                    "source_url",
                ],
                [
                    [
                        row["ibbs3"],
                        row["province"],
                        year,
                        "persons",
                        row["population"],
                        *([row["status"]] if with_map else []),
                        row["source_cell"],
                        bulletin.publication_date,
                        result["snapshot_id"],
                        bulletin.source_url,
                    ]
                    for row in rows
                ],
            ),
        ),
        PendingFile(
            name="crosswalk.json",
            role="data",
            mime_type="application/json",
            content=json_bytes(
                {
                    "source_url": CLASSIFICATION_URL,
                    "edition": 164,
                    "classification_sha256": audit["inputs"]["ibbs.json"]["sha256"],
                    "audit_date": "2026-11-23",
                    "rows": crosswalk,
                }
            ),
        ),
    ]
    if with_map:
        extra, boundary = await finish_worker(
            map_files,
            rows,
            resource_id=link.resource_id,
            source_url=bulletin.source_url,
            retrieved_at=retrieved_at,
            snapshot_id=result["snapshot_id"],
        )
        files.extend(extra)
        citation += (
            f" Boundaries: {boundary['dataset']}. {boundary['credit']} "
            f"{boundary['source_url']} {boundary['license']}: {boundary['license_url']}"
        )
        inputs.append(
            ArtifactInput(
                resource_id=boundary["version"],
                source_url=boundary["source_url"],
                file_url=boundary["archive_url"],
                format="zip",
                retrieved_at=datetime.fromisoformat(boundary["audited_on"] + "T00:00:00+00:00"),
                sha256=boundary["archive_sha256"],
                size=boundary["archive_bytes"],
                selection={**boundary, "retrieval_precision": "day"},
                retention_note="The derived snapshot is bundled as province-boundaries.geojson.",
            )
        )
        transformations.append(boundary["modifications"])
    manifest = await store.create(
        kind="regional_choropleth" if with_map else "regional_comparison",
        title=f"TÜİK province population, {year}",
        citation=citation,
        inputs=inputs,
        files=files,
        sources={0: ("population-source.xls", "application/vnd.ms-excel", body)},
        transformations=transformations,
    )
    return store.summary(manifest)


async def run(year: int, codes: list[str], *, with_map: bool = False):
    settings = Settings.from_env()
    capped = settings.model_copy(
        update={"max_response_bytes": min(settings.max_response_bytes, MAX_SOURCE_BYTES)}
    )
    http = HttpClient(capped)
    try:
        return await compare(year, codes, http, ArtifactStore(settings), with_map=with_map)
    finally:
        await http.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int, choices=YEAR_COLUMNS, required=True)
    parser.add_argument(
        "--province",
        action="append",
        default=[],
        help="İBBS level 3 code. Repeat for each province.",
    )
    parser.add_argument("--map", action="store_true", help="Render all 81 provinces for 2025.")
    args = parser.parse_args(argv)
    try:
        summary = asyncio.run(run(args.year, args.province, with_map=args.map))
    except (ValueError, OSError, SourceError, ArtifactError, ParseError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(summary.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
