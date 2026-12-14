"""Plan or recover a private, native Sheets import without issuing any writes to Drive."""

import argparse
import hashlib
import json
from pathlib import Path

from plan_update import TYPE, verified_analysis

WORKBOOK = "tuik-observations.xlsx"
FOLDER = "application/vnd.google-apps.folder"


def private_owned(item: dict, mime_type: str) -> bool:
    return (
        item.get("mimeType") == mime_type
        and item.get("ownedByMe") is True
        and item.get("shared") is False
        and item.get("trashed") is False
    )


def save_once(path: Path, value: dict) -> None:
    """Reserve an import before handing its instructions back to the operator."""
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False)


def confirm_binding(path: Path, binding: dict) -> None:
    try:
        save_once(path, binding)
    except FileExistsError:
        if json.loads(path.read_text(encoding="utf-8")) != binding:
            raise ValueError("The recovered file differs from the saved binding.") from None


def plan(directory: Path, readback: dict) -> dict:
    artifact = json.loads((directory / "local-evidence.json").read_text(encoding="utf-8"))[WORKBOOK]
    with (directory / WORKBOOK).open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != artifact["sha256"]:
        raise ValueError("The workbook differs from its verified local manifest.")

    folder = readback["folder"]
    folder_id = folder.get("id")
    if not isinstance(folder_id, str) or not folder_id or not private_owned(folder, FOLDER):
        raise ValueError("Select a private folder owned by the current account.")
    manifest = artifact["manifest_uri"]
    title = f"TÜİK pilot · {digest}"
    receipt = directory / "sheets-import-attempt.json"
    binding_path = directory / "sheets-import-binding.json"
    attempt = {"folder_id": folder_id, "title": title, "manifest_uri": manifest}
    if receipt.exists() and json.loads(receipt.read_text(encoding="utf-8")) != attempt:
        raise ValueError("The existing import attempt targets a different folder or artifact.")

    listing = readback["listing"]
    if listing.get("nextPageToken") or listing.get("incompleteSearch") is not False:
        raise ValueError("Read all exact-title matches before planning the import.")
    matches = listing["files"]
    if not matches:
        if receipt.exists() or binding_path.exists():
            raise ValueError(
                "An import was already attempted. Reconcile it before any further write."
            )
        save_once(receipt, attempt)
        return {"action": "import_once", "name": title, "parent_id": folder_id, "mime_type": TYPE}

    if len(matches) != 1:
        raise ValueError(
            "Expected at most one exact-title match. Resolve duplicates without creating."
        )
    (candidate,) = matches
    remote_id = candidate.get("id")
    if (
        not isinstance(remote_id, str)
        or not remote_id
        or not private_owned(candidate, TYPE)
        or candidate.get("name") != title
        or candidate.get("parents") != [folder_id]
    ):
        raise ValueError("The matching file is outside the verified private destination.")
    sheet_id = verified_analysis(readback["metadata"], readback["sources"], remote_id, manifest)
    binding = {
        "spreadsheet_id": remote_id,
        "analysis_sheet_id": sheet_id,
        "manifest_uri": manifest,
    }
    confirm_binding(binding_path, binding)
    return {"action": "reuse", "binding": binding}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Output directory from prepare.py")
    parser.add_argument(
        "readback", type=Path, help="Local JSON containing Drive and Sheets readbacks"
    )
    args = parser.parse_args()
    try:
        result = plan(args.directory, json.loads(args.readback.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Import planning stopped: {exc}\n")
    print(json.dumps(result, ensure_ascii=False))
