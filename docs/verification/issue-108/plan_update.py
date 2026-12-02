"""Plan one repeatable, ownership-checked Sheets write for the office handoff."""

import argparse
import json
from pathlib import Path

TYPE = "application/vnd.google-apps.spreadsheet"
LABEL = "TÜİK pilotu · paket"
ANALYSIS = "Analysis"
SOURCE = "Sources and Methods"


def plan(binding: dict, owned_matches: list, metadata: dict, sources: list, current: list) -> dict:
    """Readbacks contain the connector results for this exact workbook and range."""
    remote_id = binding["spreadsheet_id"]
    owner = owned_matches[0] if len(owned_matches) == 1 else {}
    if (
        owner.get("id") != remote_id
        or owner.get("shared") is not False
        or owner.get("mime_type") != TYPE
        or metadata.get("spreadsheetId") != remote_id
    ):
        raise ValueError("Expected one private, owner-filtered match for the bound native file.")

    manifest = binding["manifest_uri"]
    if ["Manifest URI", manifest] not in sources:
        raise ValueError("Remote workbook no longer identifies the bound artifact.")
    tabs = [item["properties"] for item in metadata["sheets"]]
    expected = {"Analysis", "Normalized Data", "Raw Data", SOURCE}
    if expected - {tab["title"] for tab in tabs}:
        raise ValueError("Imported workbook is missing required tabs.")
    (analysis,) = [tab for tab in tabs if tab["title"] == ANALYSIS]
    if analysis["sheetId"] != binding["analysis_sheet_id"]:
        raise ValueError("The Analysis sheet no longer has the bound sheet ID.")

    # Preserve a user's cells even if a prior interrupted attempt left no pilot marker.
    # Read A5:B5 immediately before issuing the plan.
    if len(current) > 1 or (current and len(current[0]) > 2):
        raise ValueError("Read exactly Analysis!A5:B5 before planning the update.")
    existing = ["" if value is None else value for value in (current[0] if current else [])]
    existing.extend(["", ""])
    if (existing[0], existing[1]) not in (("", ""), (LABEL, manifest)):
        raise ValueError("The managed range is occupied by another edit.")
    return {
        "spreadsheet_id": remote_id,
        "requests": [
            {
                "updateCells": {
                    "start": {"sheetId": analysis["sheetId"], "rowIndex": 4, "columnIndex": 0},
                    "rows": [
                        {
                            "values": [
                                {"userEnteredValue": {"stringValue": value}}
                                for value in (LABEL, manifest)
                            ]
                        }
                    ],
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
