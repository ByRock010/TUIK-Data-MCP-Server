"""Plan one repeatable, ownership-checked Sheets write for the office handoff."""

import argparse
import json
from pathlib import Path

TYPE = "application/vnd.google-apps.spreadsheet"
LABEL = "TÜİK pilotu · paket"
ANALYSIS = "Analysis"
SOURCE = "Sources and Methods"


def managed_cells(current: dict, remote_id: str, sheet_id: int) -> list[dict]:
    """Require the anchored grid response, including for an empty range."""
    invalid = "Read Analysis!A5 and Analysis!B5 as separate spreadsheet grid ranges."
    if not isinstance(current, dict) or current.get("spreadsheetId") != remote_id:
        raise ValueError(invalid)
    tabs = current.get("sheets", [])
    if len(tabs) != 1:
        raise ValueError(invalid)
    props = tabs[0].get("properties", {})
    if props.get("title") != ANALYSIS or props.get("sheetId") != sheet_id:
        raise ValueError(invalid)
    grids = tabs[0].get("data", [])
    if len(grids) != 2:
        raise ValueError(invalid)
    cells_by_column = {}
    for grid in grids:
        if grid.get("startRow") != 4:
            raise ValueError(invalid)
        rows = grid.get("rowData", [])
        cells = rows[0].get("values", []) if rows else []
        if len(rows) > 1 or len(cells) > 1 or (cells and not isinstance(cells[0], dict)):
            raise ValueError(invalid)
        cells_by_column[grid.get("startColumn", 0)] = cells[0] if cells else {}
    if cells_by_column.keys() != {0, 1}:
        raise ValueError(invalid)
    return [cells_by_column[0], cells_by_column[1]]


def verified_analysis(metadata: dict, sources: list, remote_id: str, manifest: str) -> int:
    if metadata.get("spreadsheetId") != remote_id:
        raise ValueError("Sheets metadata does not identify the expected native file.")
    manifests = [row for row in sources if row and row[0] == "Manifest URI"]
    if manifests != [["Manifest URI", manifest]]:
        raise ValueError("Remote workbook no longer identifies the bound artifact.")
    tabs = [item["properties"] for item in metadata["sheets"]]
    expected = {"Analysis", "Normalized Data", "Raw Data", SOURCE}
    if expected - {tab["title"] for tab in tabs}:
        raise ValueError("Imported workbook is missing required tabs.")
    (analysis,) = [tab for tab in tabs if tab["title"] == ANALYSIS]
    return analysis["sheetId"]


def plan(binding: dict, owned_matches: list, metadata: dict, sources: list, current: dict) -> dict:
    """Readbacks contain the connector results for this exact workbook and range."""
    remote_id = binding["spreadsheet_id"]
    owner = owned_matches[0] if len(owned_matches) == 1 else {}
    if (
        owner.get("id") != remote_id
        or owner.get("shared") is not False
        or owner.get("mime_type") != TYPE
    ):
        raise ValueError("Expected one private, owner-filtered match for the bound native file.")

    manifest = binding["manifest_uri"]
    sheet_id = verified_analysis(metadata, sources, remote_id, manifest)
    if sheet_id != binding["analysis_sheet_id"]:
        raise ValueError("The Analysis sheet no longer has the bound sheet ID.")

    cells = managed_cells(current, remote_id, sheet_id)
    desired = [{"stringValue": value} for value in (LABEL, manifest)]
    if [cell.get("userEnteredValue") for cell in cells] == desired:
        # A repeat must not rewrite rich text or other user formatting.
        return {"spreadsheet_id": remote_id, "requests": []}
    # The effective value also detects cells populated by a spilling formula
    # whose anchor is outside the range.
    if any("userEnteredValue" in cell or "effectiveValue" in cell for cell in cells):
        raise ValueError("The managed range is occupied by another edit.")
    return {
        "spreadsheet_id": remote_id,
        "requests": [
            {
                "updateCells": {
                    "start": {"sheetId": sheet_id, "rowIndex": 4, "columnIndex": 0},
                    "rows": [{"values": [{"userEnteredValue": value} for value in desired]}],
                    "fields": "userEnteredValue",
                }
            }
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Local JSON with binding and verified readbacks")
    args = parser.parse_args()
    print(json.dumps(plan(**json.loads(args.input.read_text())), ensure_ascii=False))
