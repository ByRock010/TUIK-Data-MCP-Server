"""Audit Natural Earth and HDX ADM1 archives against the province contract."""

import argparse
import gzip
import json
import re
import unicodedata
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import shapely
from gisco_audit import CROSSWALK, LIMITS, coordinates, digest, label, topology
from shapely.geometry import mapping, shape

NATURAL_EARTH = "ne_10m_admin_1_states_provinces"
HDX_ADM1 = "tur_admin1.geojson"
CRS84 = "urn:ogc:def:crs:OGC:1.3:CRS84"
WGS84_WKT = (
    'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],'
    'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)
PROJECTION = "EPSG:3035"
TOLERANCES_M = (100, 250, 500, 1000, 1500, 2000)
ARCHIVE_LIMIT = 32 * 1024 * 1024
HDX_ARCHIVE_SHA256 = "951b12e93a08464130a0ebd4c7aa85b293a85e29bee0555955dcd0a615e5de96"
HDX_PAYLOAD_SHA256 = "557a4f006716731bd726e226df19fa0a52d9f5567c05c1e51c53ae6bb41481e2"


def archive_bytes(path):
    if path.stat().st_size > ARCHIVE_LIMIT:
        raise ValueError(f"{path.name} exceeds the audit archive limit")
    return path.read_bytes()


def member(archive, name):
    info = archive.getinfo(name)
    if info.file_size > ARCHIVE_LIMIT:
        raise ValueError(f"{name} exceeds the audit member limit")
    return archive.read(info)


def folded_label(text):
    # The code is the join key. Fold case and diacritics for the corroborating name.
    normalized = unicodedata.normalize("NFKD", label(text).replace("ı", "i"))
    return "".join(char for char in normalized if not unicodedata.combining(char))


def join(rows, by_number, pattern):
    joined = {}
    differences = []
    mismatches = []
    for code, source_label, geometry in rows:
        match = re.fullmatch(pattern, code)
        if match is None or (number := int(match[1])) not in by_number:
            raise ValueError(f"Unrecognized province code: {code}")
        expected = by_number[number]
        ibbs, official = expected["ibbs3"], expected["official_label"]
        if ibbs in joined:
            raise ValueError(f"Duplicate province code: {code}")
        if label(source_label) != label(official):
            difference = {"ibbs3": ibbs, "source": source_label, "official": official}
            differences.append(difference)
            if folded_label(source_label) != folded_label(official):
                mismatches.append(ibbs)
        if geometry["type"] not in {"Polygon", "MultiPolygon"}:
            raise ValueError(f"Unsupported province geometry: {code}")
        raw = coordinates([{"geometry": geometry}])
        if any(raw[key] for key in ("open_rings", "nonfinite", "outside_lonlat_range")):
            raise ValueError(f"Invalid province coordinates: {code}")
        joined[ibbs] = (code, official, shape(geometry))
    missing = sorted({value["ibbs3"] for value in by_number.values()} - joined.keys())
    if missing:
        raise ValueError(f"Incomplete province crosswalk: {missing}")
    return (
        dict(sorted(joined.items())),
        sorted(differences, key=lambda row: row["ibbs3"]),
        sorted(mismatches),
    )


def feature_collection(joined, geometries):
    features = [
        {
            "type": "Feature",
            "properties": {"ibbs3": code, "label": official},
            "geometry": mapping(geometry),
        }
        for (code, (_, official, _)), geometry in zip(joined.items(), geometries, strict=True)
    ]
    payload = json.dumps(
        {"type": "FeatureCollection", "features": features},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    return features, payload


def geometry_qa(joined, geometries):
    """Evaluate the compact payload that a reviewed map would consume."""
    features, payload = feature_collection(joined, geometries)
    invalid = [
        code
        for code, geometry in zip(joined, geometries, strict=True)
        if geometry.geom_type not in {"Polygon", "MultiPolygon"}
        or geometry.is_empty
        or not geometry.is_valid
    ]
    counts = coordinates(features) if not invalid else None
    shared_edges = not invalid and bool(shapely.coverage_is_valid(geometries))
    if not invalid:
        check = topology(dict(zip(joined, geometries, strict=True)))
        overlap_count = len(check["overlapping_pairs"])
        gap_count = len(check["union_interior_gaps"])
    else:
        overlap_count = gap_count = None
    within_limits = (
        counts is not None
        and len(features) == LIMITS["features"]
        and counts["positions"] <= LIMITS["positions"]
        and len(payload) <= LIMITS["bytes"]
    )
    return {
        "features": len(features),
        **(counts or {}),
        "payload": digest(payload),
        "invalid_provinces": invalid,
        "shared_edges": shared_edges,
        "overlapping_pairs": overlap_count,
        "interior_gaps": gap_count,
        "within_limits": within_limits,
        "passes_geometry": (
            within_limits
            and shared_edges
            and overlap_count == gap_count == 0
            and not any(counts[key] for key in ("open_rings", "nonfinite", "outside_lonlat_range"))
        ),
    }


def natural_earth(body):
    import shapefile

    with ZipFile(BytesIO(body)) as archive:
        if member(archive, f"{NATURAL_EARTH}.prj").decode().strip() != WGS84_WKT:
            raise ValueError("Unexpected Natural Earth projection")
        version = member(archive, f"{NATURAL_EARTH}.VERSION.txt").decode().strip()
        encoding = member(archive, f"{NATURAL_EARTH}.cpg").decode().strip()
        with shapefile.Reader(
            shp=BytesIO(member(archive, f"{NATURAL_EARTH}.shp")),
            shx=BytesIO(member(archive, f"{NATURAL_EARTH}.shx")),
            dbf=BytesIO(member(archive, f"{NATURAL_EARTH}.dbf")),
            encoding=encoding,
        ) as reader:
            return version, [
                (
                    record["iso_3166_2"],
                    record["name_tr"],
                    reader.shape(record.oid).__geo_interface__,
                )
                for record in reader.iterRecords(fields=["adm0_a3", "iso_3166_2", "name_tr"])
                if record["adm0_a3"] == "TUR"
            ]


def hdx(body, catalogue):
    metadata = catalogue["result"]
    (record,) = [
        item for item in metadata["resources"] if item["name"] == "tur_admin_boundaries.geojson.zip"
    ]
    if record["size"] != len(body):
        raise ValueError("HDX archive size differs from the catalogue")
    with ZipFile(BytesIO(body)) as archive:
        document = json.loads(member(archive, HDX_ADM1))
    if document["crs"]["properties"]["name"] != CRS84:
        raise ValueError("Unexpected HDX projection")
    features = document["features"]
    props = [item["properties"] for item in features]
    if any(prop["level"] != 1 or prop["adm0_pcode"] != "TUR" for prop in props):
        raise ValueError("Unexpected HDX country or level")
    return (
        {
            "source": metadata["dataset_source"],
            "publisher": metadata["organization"]["title"],
            "resource_url": record["url"],
            "resource_modified": record["last_modified"],
            "license": metadata["license_id"],
            "license_url": metadata["license_url"],
            "dataset_date": metadata["dataset_date"],
            "dataset_dates_in_notes": [
                line.strip() for line in metadata["notes"].splitlines() if re.match(r"^- \d", line)
            ],
            "feature_version": sorted({prop["version"] for prop in props}),
            "valid_from": sorted({prop["valid_from"] for prop in props}, key=str),
            "valid_to": sorted({prop["valid_to"] for prop in props}, key=str),
        },
        [
            (item["properties"]["adm1_pcode"], item["properties"]["adm1_name1"], item["geometry"])
            for item in features
        ],
    )


def simplified_hdx(joined, geometries, *, export=None):
    import pyproj

    if not shapely.coverage_is_valid(geometries):
        raise ValueError("HDX source does not form a valid coverage")
    forward = pyproj.Transformer.from_crs("OGC:CRS84", PROJECTION, always_xy=True)
    reverse = pyproj.Transformer.from_crs(PROJECTION, "OGC:CRS84", always_xy=True)
    projected = shapely.transform(geometries, forward.transform, interleaved=False)
    original_areas = shapely.area(projected)
    trials = []
    for tolerance in TOLERANCES_M:
        simplified = shapely.coverage_simplify(projected, tolerance)
        lonlat = shapely.transform(simplified, reverse.transform, interleaved=False)
        rounded = shapely.transform(lonlat, lambda points: np.round(points, 6))
        qa = geometry_qa(joined, rounded)
        change = np.abs((shapely.area(simplified) - original_areas) / original_areas)
        trials.append(
            {
                "tolerance_m": tolerance,
                "max_province_area_change_pct": round(float(max(change)) * 100, 3),
                **qa,
            }
        )
        if qa["passes_geometry"]:
            if export is not None:
                if tolerance != 500 or qa["payload"]["sha256"] != HDX_PAYLOAD_SHA256:
                    raise ValueError("Simplification differs from the approved boundary payload")
                _, payload = feature_collection(joined, rounded)
                export.write_bytes(gzip.compress(payload, mtime=0))
            break
    else:
        if export is not None:
            raise ValueError("No HDX simplification passed the geometry audit")
    return {"projection": PROJECTION, "coordinate_decimals": 6, "trials": trials}


def audit(directory, *, export_hdx=None):
    import pyproj
    import shapefile

    by_number = {
        int(row["cip_province"]): row
        for row in json.loads(CROSSWALK.read_text(encoding="utf-8"))["crosswalk"]
    }
    earth_archive = archive_bytes(directory / "natural-earth.zip")
    hdx_archive = archive_bytes(directory / "hdxtur.zip")
    if export_hdx is not None and digest(hdx_archive)["sha256"] != HDX_ARCHIVE_SHA256:
        raise ValueError("Archive differs from the approved HDX source")
    earth_version, earth_rows = natural_earth(earth_archive)
    hdx_meta, hdx_rows = hdx(
        hdx_archive, json.loads((directory / "cod-ab-metadata.json").read_text(encoding="utf-8"))
    )
    result = {
        "limits": LIMITS,
        "shapely": shapely.__version__,
        "geos": shapely.geos_version_string,
        "pyproj": pyproj.__version__,
        "proj": pyproj.proj_version_str,
        "pyshp": shapefile.__version__,
    }
    for name, archive, rows, pattern, provenance in (
        ("natural_earth", earth_archive, earth_rows, r"TR-(\d{2})", {"version": earth_version}),
        ("hdx", hdx_archive, hdx_rows, r"TUR\.(\d{3})", hdx_meta),
    ):
        joined, spelling, mismatches = join(rows, by_number, pattern)
        geometries = [entry[2] for entry in joined.values()]
        result[name] = {
            "archive": digest(archive),
            "provenance": provenance,
            "code_join": {code: values[0] for code, values in joined.items()},
            "label_differences": spelling,
            "label_mismatches_after_diacritic_fold": mismatches,
            "source_geometry": geometry_qa(joined, geometries),
        }
        if name == "hdx":
            result[name]["simplification"] = simplified_hdx(joined, geometries, export=export_hdx)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_directory", type=Path)
    parser.add_argument("--export-hdx", type=Path, help="Save the verified 500 m GeoJSON as gzip")
    args = parser.parse_args()
    print(
        json.dumps(
            audit(args.input_directory, export_hdx=args.export_hdx),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
