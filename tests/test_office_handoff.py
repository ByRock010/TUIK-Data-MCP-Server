"""Verify the Sheets handoff planner through its documented local CLI."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "docs/verification/issue-108/plan_update.py"
FILE = "fixture-spreadsheet"
MANIFEST = "tuik-artifact://fixture/manifest.json"
LABEL = "TÜİK pilotu · paket"


@pytest.fixture
def readback():
    analysis = {"title": "Analysis", "sheetId": 0}
    return {
        "binding": {"spreadsheet_id": FILE, "analysis_sheet_id": 0, "manifest_uri": MANIFEST},
        "owned_matches": [
            {"id": FILE, "shared": False, "mime_type": "application/vnd.google-apps.spreadsheet"}
        ],
        "metadata": {
            "spreadsheetId": FILE,
            "sheets": [
                {"properties": analysis},
                *(
                    {"properties": {"title": title, "sheetId": i}}
                    for i, title in enumerate(
                        ("Normalized Data", "Raw Data", "Sources and Methods"), 1
                    )
                ),
            ],
        },
        "sources": [["Manifest URI", MANIFEST]],
        "current": {
            "spreadsheetId": FILE,
            "sheets": [
                {
                    "properties": analysis.copy(),
                    "data": [
                        {"startRow": 4},
                        {"startRow": 4, "startColumn": 1, "rowData": [{"values": [{}]}]},
                    ],
                }
            ],
        },
    }


def cli(tmp_path, readback):
    path = tmp_path / "readback.json"
    path.write_text(json.dumps(readback), encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True, timeout=10
    )


def test_blank_grid_writes_only_the_two_bound_cells_and_replay_skips_write(tmp_path, readback):
    response = cli(tmp_path, readback)
    assert response.returncode == 0, response.stderr
    plan = json.loads(response.stdout)
    assert plan["spreadsheet_id"] == FILE
    (request,) = plan["requests"]
    assert request == {
        "updateCells": {
            "start": {"sheetId": 0, "rowIndex": 4, "columnIndex": 0},
            "rows": [
                {
                    "values": [
                        {"userEnteredValue": {"stringValue": value}} for value in (LABEL, MANIFEST)
                    ]
                }
            ],
            "fields": "userEnteredValue",
        }
    }
    grids = readback["current"]["sheets"][0]["data"]
    for grid, cell in zip(grids, request["updateCells"]["rows"][0]["values"], strict=True):
        grid["rowData"] = [{"values": [cell]}]
    grids.reverse()
    retry = cli(tmp_path, readback)
    assert retry.returncode == 0, retry.stderr
    assert json.loads(retry.stdout) == {"spreadsheet_id": FILE, "requests": []}


@pytest.mark.parametrize(
    "cell",
    [
        {"userEnteredValue": {"formulaValue": '=""'}, "effectiveValue": {"stringValue": ""}},
        {"userEnteredValue": {"formulaValue": '="TÜİK pilotu · paket"'}},
        {"effectiveValue": {"numberValue": 0}},
        {"userEnteredValue": {"stringValue": "Manual edit"}},
        {"userEnteredValue": {"stringValue": LABEL}},
    ],
)
def test_occupied_cells_never_produce_a_write(tmp_path, readback, cell):
    readback["current"]["sheets"][0]["data"][0]["rowData"] = [{"values": [cell]}]
    result = cli(tmp_path, readback)
    assert result.returncode != 0 and "occupied" in result.stderr and not result.stdout


@pytest.mark.parametrize(
    "wrong_grid", ["values_only", "other_file", "other_sheet", "one_cell", "other_row"]
)
def test_unbound_or_partial_grid_readback_is_refused(tmp_path, readback, wrong_grid):
    current = readback["current"]
    tab = current["sheets"][0]
    match wrong_grid:
        case "values_only":
            readback["current"] = []
        case "other_file":
            current["spreadsheetId"] = "other"
        case "other_sheet":
            tab["properties"]["sheetId"] = 99
        case "one_cell":
            tab["data"].pop()
        case "other_row":
            tab["data"][0]["startRow"] = 0
    result = cli(tmp_path, readback)
    assert result.returncode != 0 and "separate spreadsheet grid ranges" in result.stderr
    assert not result.stdout


@pytest.mark.parametrize("invalid", ["foreign", "shared", "duplicate_manifest"])
def test_requires_private_owner_and_unambiguous_manifest(tmp_path, readback, invalid):
    if invalid == "foreign":
        readback["owned_matches"][0]["id"] = "another-private-file"
    elif invalid == "shared":
        readback["owned_matches"][0]["shared"] = True
    else:
        readback["sources"].append(["Manifest URI", "another-manifest"])
    result = cli(tmp_path, readback)
    assert result.returncode != 0 and not result.stdout


@pytest.fixture
def import_readback(tmp_path, readback):
    import hashlib

    workbook = b"synthetic workbook input"
    (tmp_path / "tuik-observations.xlsx").write_bytes(workbook)
    digest = hashlib.sha256(workbook).hexdigest()
    (tmp_path / "local-evidence.json").write_text(
        json.dumps({"tuik-observations.xlsx": {"manifest_uri": MANIFEST, "sha256": digest}}),
        encoding="utf-8",
    )
    folder = {
        "id": "pilot-folder",
        "mimeType": "application/vnd.google-apps.folder",
        "shared": False,
        "trashed": False,
        "ownedByMe": True,
    }
    native = folder | {
        "id": FILE,
        "name": f"TÜİK pilot · {digest}",
        "mimeType": "application/vnd.google-apps.spreadsheet",
        "parents": [folder["id"]],
    }
    return (
        {
            "folder": folder,
            "listing": {"files": [], "incompleteSearch": False},
            "metadata": readback["metadata"],
            "sources": readback["sources"],
        },
        native,
    )


def import_plan(tmp_path, readback):
    script = SCRIPT.with_name("plan_import.py")
    path = tmp_path / "import-readback.json"
    path.write_text(json.dumps(readback), encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(script), str(tmp_path), str(path)],
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_import_emits_create_once_then_recovers_the_same_id(tmp_path, import_readback):
    readback, native = import_readback
    first = import_plan(tmp_path, readback)
    assert first.returncode == 0, first.stderr
    assert json.loads(first.stdout) == {
        "action": "import_once",
        "name": native["name"],
        "parent_id": native["parents"][0],
        "mime_type": native["mimeType"],
    }
    unknown = import_plan(tmp_path, readback)
    assert unknown.returncode != 0 and "already attempted" in unknown.stderr and not unknown.stdout

    readback["listing"]["files"] = [native]
    for _ in range(2):
        resumed = import_plan(tmp_path, readback)
        assert resumed.returncode == 0, resumed.stderr
        assert json.loads(resumed.stdout) == {
            "action": "reuse",
            "binding": {"spreadsheet_id": FILE, "analysis_sheet_id": 0, "manifest_uri": MANIFEST},
        }

    native["id"] = readback["metadata"]["spreadsheetId"] = "different-file"
    replacement = import_plan(tmp_path, readback)
    assert replacement.returncode != 0 and "differs from the saved binding" in replacement.stderr
    assert not replacement.stdout


@pytest.mark.parametrize(
    "invalid",
    [
        "hash",
        "foreign_folder",
        "partial_query",
        "duplicate",
        "shared_file",
        "other_parent",
        "manifest",
    ],
)
def test_import_refuses_to_write_for_unverified_inputs(tmp_path, import_readback, invalid):
    readback, native = import_readback
    match invalid:
        case "hash":
            (tmp_path / "tuik-observations.xlsx").write_bytes(b"changed")
        case "foreign_folder":
            readback["folder"]["ownedByMe"] = False
        case "partial_query":
            readback["listing"]["nextPageToken"] = "page-2"
        case "duplicate":
            readback["listing"]["files"] = [native, native | {"id": "duplicate"}]
        case "shared_file":
            readback["listing"]["files"] = [native | {"shared": True}]
        case "other_parent":
            readback["listing"]["files"] = [native | {"parents": ["unrelated-folder"]}]
        case "manifest":
            readback["listing"]["files"] = [native]
            readback["sources"] = [["Manifest URI", "unrelated-artifact"]]
    result = import_plan(tmp_path, readback)
    assert result.returncode != 0 and not result.stdout
    assert not (tmp_path / "sheets-import-attempt.json").exists()
    assert not (tmp_path / "sheets-import-binding.json").exists()
