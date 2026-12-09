"""The issue #107 GISCO audit fails a file whose CRS, level or labels are wrong."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("shapely")

SCRIPT = Path(__file__).resolve().parents[1] / "docs/verification/issue-107/gisco_audit.py"


def harness():
    spec = importlib.util.spec_from_file_location("issue_107_gisco_audit", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


audit = harness()
CROSSWALK = {
    row["ibbs3"]: row
    for row in json.loads(audit.CROSSWALK.read_text(encoding="utf-8"))["crosswalk"]
}


def provinces():
    """81 adjoining cells inside Türkiye's range, one per İBBS level 3 code."""
    features = []
    for index, code in enumerate(sorted(CROSSWALK)):
        column, row = index % 9, index // 9
        # Neighbours share exact edges: each bound is computed once from its row.
        left, right = 26 + 2 * column, 28 + 2 * column
        bottom, top = 36 + 0.6 * row, 36 + 0.6 * (row + 1)
        ring = [[left, bottom], [right, bottom], [right, top], [left, top], [left, bottom]]
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "NUTS_ID": code,
                    "CNTR_CODE": "TR",
                    "LEVL_CODE": 3,
                    "NAME_LATN": CROSSWALK[code]["labour_label"],
                },
                "geometry": {"type": "MultiPolygon", "coordinates": [[ring]]},
            }
        )
    return {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::4326"}},
        "features": features,
    }


def verdict(document):
    return audit.scale(json.dumps(document).encode(), CROSSWALK)


def test_a_complete_lonlat_level_3_file_passes():
    result = verdict(provinces())
    assert result["passes_qa"] and result["failed_checks"] == []


def web_mercator(document):
    document["crs"]["properties"]["name"] = "urn:ogc:def:crs:EPSG::3857"


def level_2(document):
    document["features"][0]["properties"]["LEVL_CODE"] = 2


def relabelled(document):
    document["features"][0]["properties"]["NAME_LATN"] = "Ankara"


@pytest.mark.parametrize(
    "change, failed",
    [(web_mercator, ["crs"]), (level_2, ["level"]), (relabelled, ["labels"])],
)
def test_a_wrong_crs_level_or_label_fails_the_verdict(change, failed):
    document = provinces()
    change(document)
    result = verdict(document)
    assert not result["passes_qa"]
    assert result["failed_checks"] == failed
