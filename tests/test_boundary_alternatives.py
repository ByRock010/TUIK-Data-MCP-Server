"""Verify the offline boundary audit's join and pre-normalization checks."""

from importlib import import_module
from pathlib import Path

import pytest

pytest.importorskip("shapely")

AUDIT_DIR = Path(__file__).resolve().parents[1] / "docs/verification/issue-107"


@pytest.fixture
def audit(monkeypatch):
    monkeypatch.syspath_prepend(str(AUDIT_DIR))
    return import_module("alternative_audit")


def province(code, name):
    ring = [[29, 40], [30, 40], [30, 41], [29, 41], [29, 40]]
    return code, name, {"type": "Polygon", "coordinates": [ring]}


def test_code_joins_and_spelling_differences_are_distinct(audit):
    crosswalk = {30: {"ibbs3": "TRB24", "official_label": "HAKKARİ"}}
    joined, spelling, mismatches = audit.join(
        [province("TR-30", "Hakkâri")], crosswalk, r"TR-(\d{2})"
    )
    assert joined["TRB24"][:2] == ("TR-30", "HAKKARİ")
    assert spelling == [{"ibbs3": "TRB24", "source": "Hakkâri", "official": "HAKKARİ"}]
    assert mismatches == []
    assert audit.join([province("TR-30", "Ankara")], crosswalk, r"TR-(\d{2})")[2] == ["TRB24"]


def test_duplicate_missing_or_open_geometry_is_refused(audit):
    crosswalk = {30: {"ibbs3": "TRB24", "official_label": "HAKKARİ"}}
    valid = province("TR-30", "Hakkâri")
    pattern = r"TR-(\d{2})"
    with pytest.raises(ValueError, match="Duplicate"):
        audit.join([valid, valid], crosswalk, pattern)
    with pytest.raises(ValueError, match="Incomplete"):
        audit.join([], crosswalk, pattern)
    valid[2]["coordinates"][0].pop()
    with pytest.raises(ValueError, match="Invalid province coordinates"):
        audit.join([valid], crosswalk, pattern)
