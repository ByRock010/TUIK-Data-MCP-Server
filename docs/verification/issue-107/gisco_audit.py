"""Reproduce the issue #107 GISCO NUTS 2024 level 3 audit from local source bytes."""

import argparse
import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path

import shapely
from shapely import STRtree
from shapely.geometry import shape
from shapely.ops import unary_union
from shapely.validation import explain_validity

SCALES = ("60M", "20M", "10M", "03M", "01M")
GEOJSON = "NUTS_RG_{}_2024_4326_LEVL_3.geojson"
DOCUMENTS = (
    "datasets.json",
    "nuts-2024-files.json",
    "nuts-2024-release-notes.txt",
    "nuts-2024-metadata.xml",
)
LIMITS = {"features": 81, "positions": 25_000, "bytes": 512 * 1024}
# The files are named for EPSG:4326 and, as GeoJSON, list longitude before latitude;
# the range check below confirms that order.
CRS = "urn:ogc:def:crs:EPSG::4326"
LEVEL = 3
POLYGONS = {"Polygon", "MultiPolygon"}
LONGITUDE = (25.0, 45.5)
LATITUDE = (35.0, 42.5)
CROSSWALK = Path(__file__).parents[1] / "issue-106" / "evidence-2026-11-23.json"
CASE = str.maketrans({"İ": "i", "I": "ı"})
KM_PER_DEGREE = 111.32
LINEAGE = re.compile(r"<gmd:statement>\s*<gco:CharacterString>(.*?)</gco:CharacterString>", re.S)
METADATA_TITLE = re.compile(
    r"<gmd:citation>\s*<gmd:CI_Citation>\s*<gmd:title>\s*<gco:CharacterString>(.*?)<", re.S
)
STAMP = re.compile(r"<gmd:dateStamp>\s*<gco:DateTime>(.*?)<", re.S)


def label(value):
    return unicodedata.normalize("NFC", value).strip().translate(CASE).casefold()


def digest(body):
    return {"bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}


def rings(geometry):
    polygons = geometry["coordinates"]
    if geometry["type"] == "Polygon":
        polygons = [polygons]
    for polygon in polygons:
        yield from polygon


def square_km(geometry):
    """Approximate area on a local equirectangular projection at the geometry's latitude."""
    latitude = math.radians(geometry.centroid.y)
    scaled = shapely.transform(geometry, lambda points: points * [math.cos(latitude), 1])
    return round(scaled.area * KM_PER_DEGREE**2, 2)


def coordinates(document):
    positions = open_rings = nonfinite = outside = 0
    for feature in document:
        for ring in rings(feature["geometry"]):
            positions += len(ring)
            open_rings += ring[0] != ring[-1]
            for x, y, *_ in ring:
                if not (math.isfinite(x) and math.isfinite(y)):
                    nonfinite += 1
                elif not (LONGITUDE[0] <= x <= LONGITUDE[1] and LATITUDE[0] <= y <= LATITUDE[1]):
                    outside += 1
    return {
        "positions": positions,
        "open_rings": open_rings,
        "nonfinite": nonfinite,
        "outside_lonlat_range": outside,
    }


def topology(geometries):
    codes = sorted(geometries)
    tree = STRtree([geometries[code] for code in codes])
    overlaps = []
    for left, code in enumerate(codes):
        for right in sorted(tree.query(geometries[code])):
            if right <= left:
                continue
            shared = geometries[code].intersection(geometries[codes[right]])
            if shared.area > 0:
                overlaps.append({"codes": [code, codes[right]], "area_km2": square_km(shared)})
    union = unary_union(list(geometries.values()))
    gaps = []
    for polygon in getattr(union, "geoms", [union]):
        for ring in polygon.interiors:
            hole = shapely.Polygon(ring)
            point = hole.representative_point()
            gaps.append(
                {
                    "area_km2": square_km(hole),
                    "point": [round(point.x, 3), round(point.y, 3)],
                    "touching": sorted(
                        code for code in codes if geometries[code].intersects(hole.exterior)
                    ),
                }
            )
    return {
        "overlapping_pairs": overlaps,
        "union_interior_gaps": sorted(gaps, key=lambda gap: gap["point"]),
    }


def scale(body, crosswalk):
    document = json.loads(body)
    features = [
        item for item in document["features"] if item["properties"].get("CNTR_CODE") == "TR"
    ]
    subset = json.dumps(
        {"type": "FeatureCollection", "crs": document.get("crs"), "features": features},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    codes = [item["properties"]["NUTS_ID"] for item in features]
    if len(codes) != len(set(codes)):
        raise ValueError("Duplicate NUTS_ID")
    geometries = {}
    invalid = {}
    for item in features:
        code = item["properties"]["NUTS_ID"]
        geometry = shape(item["geometry"])
        if not geometry.is_valid:
            invalid[code] = explain_validity(geometry).partition("[")[0]
        geometries[code] = geometry
    counts = coordinates(features)
    result = {
        "crs": ((document.get("crs") or {}).get("properties") or {}).get("name"),
        "features": len(features),
        "geometry_types": sorted({item["geometry"]["type"] for item in features}),
        "turkiye_geojson": digest(subset),
        "empty": sorted(code for code, item in geometries.items() if item.is_empty),
        "invalid": invalid,
        "levels": sorted({item["properties"].get("LEVL_CODE") for item in features}, key=str),
        "missing_codes": sorted(crosswalk.keys() - geometries.keys()),
        "unmatched_codes": sorted(geometries.keys() - crosswalk.keys()),
        "label_differences": sorted(
            code
            for code, item in ((item["properties"]["NUTS_ID"], item) for item in features)
            if code in crosswalk
            and label(item["properties"].get("NAME_LATN") or "")
            != label(crosswalk[code]["official_label"])
        ),
        **counts,
        **topology(geometries),
    }
    result["within_limits"] = (
        result["features"] == LIMITS["features"]
        and counts["positions"] <= LIMITS["positions"]
        and len(subset) <= LIMITS["bytes"]
    )
    checks = {
        "crs": result["crs"] == CRS,
        "level": result["levels"] == [LEVEL],
        "geometry_types": set(result["geometry_types"]) <= POLYGONS,
        "limits": result["within_limits"],
        "codes": not (result["missing_codes"] or result["unmatched_codes"]),
        "labels": not result["label_differences"],
        "empty": not result["empty"],
        "validity": not result["invalid"],
        "rings": not counts["open_rings"],
        "coordinates": not (counts["nonfinite"] or counts["outside_lonlat_range"]),
        "overlaps": not result["overlapping_pairs"],
        "gaps": not result["union_interior_gaps"],
    }
    result["failed_checks"] = sorted(name for name, passed in checks.items() if not passed)
    result["passes_qa"] = not result["failed_checks"]
    return result


def provenance(documents):
    datasets = json.loads(documents["datasets.json"])["nuts-2024"]
    listed = json.loads(documents["nuts-2024-files.json"])["geojson"]
    notes = documents["nuts-2024-release-notes.txt"].decode()
    metadata = documents["nuts-2024-metadata.xml"].decode()
    return {
        "dataset_date": datasets["date"],
        "dataset_title": datasets["title"],
        "files_listed": [GEOJSON.format(item) in listed for item in SCALES],
        "release_notes": [line.strip() for line in notes.splitlines() if line.strip()],
        "metadata_title": METADATA_TITLE.search(metadata).group(1).strip(),
        "metadata_stamp": STAMP.search(metadata).group(1).strip(),
        "metadata_lineage_sources": [
            source
            for source in ("EuroBoundaryMap (EBM) v2020", "GAUL", "TurkStat", "OpenStreetMap")
            if source in LINEAGE.search(metadata).group(1)
        ],
    }


def audit(directory):
    crosswalk = {
        row["ibbs3"]: row for row in json.loads(CROSSWALK.read_text(encoding="utf-8"))["crosswalk"]
    }
    documents = {name: (directory / name).read_bytes() for name in DOCUMENTS}
    names = [GEOJSON.format(item) for item in SCALES]
    files = {name: (directory / name).read_bytes() for name in names}
    return {
        "inputs": {name: digest(body) for name, body in {**documents, **files}.items()},
        "limits": LIMITS,
        "geos": shapely.geos_version_string,
        "shapely": shapely.__version__,
        "provenance": provenance(documents),
        "scales": {
            item: scale(files[name], crosswalk) for item, name in zip(SCALES, names, strict=True)
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.input_directory), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
