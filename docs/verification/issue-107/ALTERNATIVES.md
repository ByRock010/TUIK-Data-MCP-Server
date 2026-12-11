# Alternative province boundaries for #107

9 December 2026 · [Regional boundary ADR](../../adr/0007-regional-data-and-boundaries.md)

Both candidates join all 81 province codes to the official İBBS level 3
crosswalk in the ADR. The audited 500 m HDX COD-AB v01 layer was accepted
on 10 December 2026 for thematic maps of the annual 2025 ADNKS total
resident population. The map uses the version and attribution recorded here.

| Candidate | Coordinate positions | Compact GeoJSON | Geometry QA |
| --- | ---: | ---: | --- |
| Natural Earth Admin 1 v5.1.1 | 9,856 | 390,338 bytes | Pass |
| HDX ADM1 v01, source geometry | 373,629 | 12,604,546 bytes | Exceeds the size and position limits |
| HDX, 100 m shared-edge simplification | 74,369 | 1,630,997 bytes | Exceeds both limits |
| HDX, 250 m shared-edge simplification | 39,063 | 861,913 bytes | Exceeds both limits |
| HDX, 500 m shared-edge simplification | 23,084 | 513,998 bytes | Pass |

The budget is 25,000 positions and 512 KiB of compact uncompressed GeoJSON.
The compact payload contains only the geometry, İBBS code and official
Turkish label. The audit joins Natural Earth ISO 3166-2 and HDX province codes
through the province number in the #106 crosswalk, then checks the names.
Natural Earth has two spelling differences and HDX has 42, all explained by
case or diacritics. The committed evidence records every difference and both
81-row code joins. The national feature is excluded.

For HDX, the audit simplifies the whole province coverage together in
EPSG:3035 with GEOS, converts back to CRS84, and rounds to six decimals before
revalidating. The first passing trial was 500 m. All polygons are valid with
shared edges, zero interior gaps and zero intersecting polygon areas. The
largest absolute area change in the projected geometry was 0.203% of the
source province area. That measurement describes simplification on the
recorded source geometry.

## Date and attribution

- **Natural Earth.** The publisher releases the product as public-domain data.
  Version 5.1.1 identifies the product archive. A Türkiye-specific boundary
  date remains unverified. [Admin 1 product](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-admin-1-states-provinces/) ·
  [Publisher terms](https://www.naturalearthdata.com/about/terms-of-use/)
- **HDX.** OCHA FISS credits the General Command of Mapping, via the Regional
  IM Working Group for Europe. The catalogue dates creation and last edit of
  the source geometry to 30 March 2014. All 81 features specify validity from
  1 January 2022 with an open-ended end date. The catalogue records review on
  16 January 2025. The December 2026 resource timestamp identifies the archive
  publication. It supplies no later boundary measurement. [HDX catalogue API](https://data.humdata.org/api/3/action/package_show?id=cod-ab-tur)
- **Proposed map credit.** Use “General Command of Mapping via Regional IM
  Working Group (Europe), OCHA FISS / HDX, Türkiye COD-AB v01, CC BY 3.0 IGO.
  Simplified at 500 m.” Keep the licence and source links in the artifact
  manifest and the credit visible on exported maps. The observation source
  remains TÜİK with its own citation. [CC BY 3.0 IGO terms](https://creativecommons.org/licenses/by/3.0/igo/legalcode)

## Reproduce

Download the three inputs to one directory using the names below. Use the HDX
resource URL in the evidence, since the catalogue can replace a resource ID.
The script reads only local files and the committed crosswalk.

| Input | Source |
| --- | --- |
| `natural-earth.zip` | [Natural Earth 1:10m Admin 1 archive](https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_1_states_provinces.zip) |
| `cod-ab-metadata.json` | [HDX COD-AB catalogue response](https://data.humdata.org/api/3/action/package_show?id=cod-ab-tur) |
| `hdxtur.zip` | [HDX GeoJSON archive for the recorded resource](https://data.humdata.org/dataset/d74086a0-f398-4474-9e12-1b9a70907bd0/resource/5c09ac29-d417-46c1-aa22-12f812d690b6/download/tur_admin_boundaries.geojson.zip) |

```sh
python -m venv /tmp/tuik-boundary-audit
/tmp/tuik-boundary-audit/bin/pip install shapely==2.2.0 pyproj==3.7.2 pyshp==2.4.2 numpy==2.5.5
/tmp/tuik-boundary-audit/bin/python -W error \
  docs/verification/issue-107/alternative_audit.py /path/to/inputs > /tmp/alternative-audit.json
cmp /tmp/alternative-audit.json docs/verification/issue-107/alternatives-2026-12-09.json
```

The evidence includes archive and payload SHA-256 hashes and the geometry
library versions. Identical inputs and versions should reproduce the evidence.
Any changed payload digest needs a new review. To regenerate the bundled
gzip, pass `--export-hdx src/tuik_mcp/data/hdx-tur-adm1-v01.geojson.gz` to the
same audit command. The approved archive and payload digests are checked
before writing the derivative. The uncompressed GeoJSON is the hashed
payload used by the map.
