# ADR 0007 · Regional comparisons and boundary eligibility

**Status** · Accepted for the bounded province-population pilot, 2026-12-10.
**Audit dates** · 2026-11-23 (TÜİK), 2026-12-07 (GISCO) and 2026-12-09
(alternative sources), Europe/Istanbul.
**Tracking** · [Research #106](https://github.com/ByRock010/TUIK-Data-MCP-Server/issues/106)
and [choropleth #107](https://github.com/ByRock010/TUIK-Data-MCP-Server/issues/107).

## Decision

Use official İBBS edition 164 codes and labels for province comparisons.
The current comparison reads the audited 2024 and 2025 ADNKS workbook.
Approve **2025 annual end-of-year resident population, persons, all 81
İBBS level 3 provinces** as the first choropleth. Keep the published national
total as a separate reference in the comparison. Other measures, years,
frequencies and geography levels require their own validation for maps.

Use the [audited HDX Türkiye COD-AB v01 ADM1 snapshot](../verification/issue-107/ALTERNATIVES.md)
for this thematic map. HDX records the original geometry as 30 March 2014
and the publisher's review as 16 January 2025. All 81 features carry a
validity start of 1 January 2022 and an open end. The 2025 observation year
falls within that declared validity. The December 2026 archive timestamp
records publication of the resource. The map describes province populations
using that versioned geometry and is unsuitable for legal boundary or
survey uses.

CC BY 3.0 IGO permits the attributed redistribution of the simplified layer.
Pin the reviewed 500 m shared-edge derivative, its archive and payload
digests, the feature vintage and the license. Credit the General Command of
Mapping via Regional IM Working Group (Europe), OCHA FISS / HDX, on both
exports and keep source and licence links in the bundle. The simplified
payload passes the 81-code join, topology and size checks. Rendering uses
the local snapshot without a tile service.
[HDX catalogue](https://data.humdata.org/dataset/cod-ab-tur) ·
[CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/)

The CIP, GISCO and Natural Earth evaluations below document the inputs and
remaining eligibility gaps for those layers.

## Scope and inputs

The audit uses the TÜİK Coğrafi İstatistik Portalı (CIP) menu and its own
`GetMapData` request shape. The menu advertised 80 entries on the audit date.
These internal frontend paths have no observed stability commitment. Obtain
indicator IDs, allowed levels and `kaynak`, `kayitSayisi` and `period` from the
menu. Restrict probes to the sampled IDs and levels. The source returned HTTP
200 for all inputs listed below. Byte sizes and SHA-256 hashes are in the dated
[evidence and 81-row crosswalk](../verification/issue-106/evidence-2026-11-23.json).

| Local input | First-party source or lookup |
| --- | --- |
| `sideMenu.json` | [CIP menu](https://cip.tuik.gov.tr/assets/sideMenu.json?v=2.000) |
| `nuts2.json`, `nuts3.json` | [CIP level 2](https://cip.tuik.gov.tr/assets/geometri/nuts2.json), [CIP level 3](https://cip.tuik.gov.tr/assets/geometri/nuts3.json) |
| `ibbs.json` | [İBBS 2005 edition 164, complete hierarchy](https://siniflama.tuik.gov.tr/Classifications/GetSiniflamaSatir?surumId=164&seviye=0&kod=0) from the [classification edition](https://siniflama.tuik.gov.tr/Classifications/ClassificationsSatir?surumId=164) |
| `population.json`, `population-l2.json` | [CIP province population](https://cip.tuik.gov.tr/Home/GetMapData?kaynak=medas&duzey=3&gostergeNo=ADNKS-GK137473-O29001&kayitSayisi=5&period=yillik), [level 2 population](https://cip.tuik.gov.tr/Home/GetMapData?kaynak=medas&duzey=2&gostergeNo=ADNKS-GK137473-O29001&kayitSayisi=5&period=yillik) |
| `housing.json` | [CIP province house sales](https://cip.tuik.gov.tr/Home/GetMapData?kaynak=ilGostergeleri&duzey=3&gostergeNo=INS-GK055-O006&kayitSayisi=5&period=yillik) |
| `unemployment-l3.json`, `unemployment-l2.json` | [CIP province unemployment](https://cip.tuik.gov.tr/Home/GetMapData?kaynak=medas&duzey=3&gostergeNo=ISGD-GK18575-O18504&kayitSayisi=5&period=yillik), [level 2 unemployment](https://cip.tuik.gov.tr/Home/GetMapData?kaynak=medas&duzey=2&gostergeNo=ISGD-GK18575-O18504&kayitSayisi=5&period=yillik) |
| `population.xls` | **İllere göre il/ilçe merkezi, belde/köy nüfusu ve yıllık nüfus artış hızı** in release 53899, 2026-02-09. [ADNKS bulletin](https://veriportali.tuik.gov.tr/tr/press/53899). |
| `labour.xls` | **İl düzeyinde işsizlik oranı** in release 57996, 2026-03-25. [Annual and regional labour bulletin](https://veriportali.tuik.gov.tr/tr/press/57996). |

For the two XLS files, resolve the bulletin by `GET /api/tr/press/{id}` on
`veriportali.tuik.gov.tr` and take its exact-title link from `tables` or
`statisticalTables`. Follow the returned URL with the existing audited
[portal headers and download pacing](../TUIK_SOURCES.md). Download links can
rotate. The retrieval date and hashes identify the observed snapshots.

## Geography and join results

The official hierarchy has 1 national code (`TR`), 12 İBBS level 1 regions,
26 level 2 regions and 81 level 3 provinces. The Classification Server's raw
`duzey` uses 1 for the country and 4 for provinces. CIP uses `duzey=3` for
provinces, exposes unpadded `duzeyKodu` in its indicator rows, and gives the
canonical `nutsKodu` and parent `bolgeKodu` in its geometry properties. At
level 2, CIP `duzeyKodu` is already an İBBS code. An administrative district
(`ilçe`) is below province. Its identifiers and boundaries are separate. The
population menu's 4 and 5 entries are outside this audit.

- **Province completeness.** CIP level 3 geometry, TÜİK edition 164 and the
  labour workbook cover the same 81 İBBS level 3 codes, with no duplicate,
  missing or unmatched province codes. All 81 CIP parent codes match the
  official level 2 parent. The workbook's `TR` national row is kept separate.
  CIP's population, housing and labour province series each contain those
  same 81 numeric geography keys. The full crosswalk includes e.g. `34 →
  TR100 → İstanbul`. Numeric codes are strings with an explicit CIP namespace.
- **Labels.** After Turkish-aware case normalization, CIP labels match the
  official classification in 79 of 81 cases. The two discrepancies are
  `TR714` (`NEVSEHİR` vs `NEVŞEHİR`) and `TR721` (`KAYSERI` vs `KAYSERİ`).
  Both match by code and parent, and the labour worksheet independently
  gives the official spelling. Use canonical labels from the edition. Retain
  both raw spellings in evidence. Any other ambiguous or unmatched key fails
  the complete comparison rather than receiving a guessed province.
- **Level 2 check.** The CIP level 2 geometry and both sampled level 2 series
  have all 26 codes. Provincial population sums match every CIP level 2
  value for 2021–2025 (130 comparisons). An unemployment rate requires its
  source-published regional estimate. A mean or sum of provincial rates
  cannot substitute for it.

## Audited indicator coverage

| Indicator | Audited geography and periods | Evidence and limits |
| --- | --- | --- |
| ADNKS end-of-year resident population, persons | 81 provinces and 26 level 2 regions, 2021–2025 | All 162 provincial 2024/2025 values match the bulletin's sheet `t1`, columns `B:C`, with province names resolved against the official code list. The 2025 provincial sum is 86,092,168. The bulletin documents annual end-of-year counts and changes in administrative divisions. Monthly comparisons and district joins are outside scope. [ADNKS metadata](https://veriportali.tuik.gov.tr/tr/press/53899/metadata). |
| Residential sales, counts | 81 provinces annually, 2021–2025 in CIP | The five provincial sums equal the **post-revision** national house-sales totals in Table 2 of the revision released with bulletin 58340. For 2025 the old total is 1,688,910 and the revised total is 1,760,292. Store the release vintage. The portal separately advertises monthly province data since 2013. Its full CSV exceeded this audit's 10 MiB limit, so monthly rows are excluded. Level 2 and district totals are outside the audited series. [Revision report, Table 2](https://veriportali.tuik.gov.tr/api/tr/data/downloads?p=bfDCSkHrLOZKFgfdnQSewLEIe%2FqAxoZ0v%2Ff%2B%2FYjygnL9tKGACzjLCsCmNU6cYviYppSqXuDtWBm%2B7mVB35TCSSBOf6KKeentbbPOKR2uGms0Np%2B6sdYGJJZ40TlBh%2BVl&pid=58340&t=r) · [Province dataflow](https://veriportali.tuik.gov.tr/tr/databrowser/tuik/TR%2CDF_SATIS_SEKLI_DURUMU_ILILCE_V3%2C1.0). |
| Unemployment rate (ages 15+), percent | 81 provinces annually, 2022–2025. CIP level 2 has 26 regions, 2021–2025. | All 324 provincial CIP rates equal the XLS estimates rounded to one decimal. Use the XLS `Tablo` with 95% confidence intervals and the published caution flag for reporting (10, 6, 7 and 9 flagged provinces across 2022–2025). Annual province 2021 and 2026 are absent from the observed workbook. Monthly province and district rates are unsupported. Do not transfer national monthly estimates to regions. [Annual and regional bulletin](https://veriportali.tuik.gov.tr/tr/press/57996) · [Historical methodology](https://veriportali.tuik.gov.tr/tr/press/53838/metadata). |

The first table profile accepts one listed indicator, one audited annual
period and at most 81 province codes. It returns the exact values and unit,
source URL, reference period, snapshot/release vintage and missing status. For
unemployment it also returns the confidence interval and caution flag. Keep
national totals as reference rows. Output outside the audited level, period or
measure is explicitly unsupported. Record the selected source and any revisions
before comparing across years or combining population denominators with counts.

The [local comparison pilot](../REGIONAL_TABLE.md) implements the audited 2024
and 2025 ADNKS workbook profile and includes the code crosswalk with its results.

## Boundary and reuse contract

The tested province file contains 81 `MultiPolygon` features, 10,157 positions
and 233,221 bytes. The file declares OGC CRS84 (longitude, latitude). Its
contents give neither a boundary year nor a geometry-specific licence. The
retrieval date and İBBS classification edition establish snapshot and code
provenance. Geometry vintage remains unknown. GEOS 3.14.1 finds self-
intersecting rings for İstanbul `TR100`, İzmir `TR310`, Muğla `TR323` and Sinop
`TR823`. Raw coordinates stay in the local audit input. The committed evidence
contains source identifiers, counts, hashes and validity diagnostics.

The institutional legal notice allows reuse of published data with attribution.
The CIP frontend also names optional third-party basemap layers. That attribution
does not establish the rights holder or redistribution terms for its separate
province vector asset. Require source confirmation for bundled geometry and
exported maps, including permitted simplification and public redistribution.
GISCO is evaluated separately [below](#gisco-nuts-2024-evaluation-2026-12-07).
Do not assume commercial rights or treat its boundaries as interchangeable
with CIP. [TÜİK legal notice](https://www.tuik.gov.tr/Kurumsal/Yasal_Uyari) · [GISCO terms](https://ec.europa.eu/eurostat/en/web/gisco/geodata/statistical-units).

For each province map profile, require an explicit boundary vintage, declared coverage
date compatible with the observation period, source/licence, original and
processed hashes, CRS and code scheme. Limit the candidate to level 3, 81
features, 25,000 coordinate positions and 512 KiB uncompressed GeoJSON. Validate
coordinate order and ranges, ring closure, finite values, non-empty polygons,
GEOS validity, complete code coverage and shared edges and overlaps. Default
to the original geometry when it meets these limits. If simplification is
needed, use a topology-preserving shared-edge method in a recorded metre-based
projection. Record tolerance and revalidate after conversion to CRS84. Reject
features and snapshots that fail these checks. Keep the same exact-value table
when geometry is unavailable.

## GISCO NUTS 2024 evaluation (2026-12-07)

Eurostat GISCO publishes NUTS 2024 region files at five scales. The audit
retrieved the five level 3 files in EPSG:4326 from the
[GISCO distribution](https://gisco-services.ec.europa.eu/distribution/v2/nuts/)
(`geojson/NUTS_RG_{scale}_2024_4326_LEVL_3.geojson`). It also retrieved that
service's `datasets.json`, `nuts-2024-files.json`,
`nuts-2024-release-notes.txt` and `nuts-2024-metadata.xml`. Hashes and
diagnostics are in the dated
[evidence](../verification/issue-107/evidence-2026-12-07.json). The audit keeps
features with `CNTR_CODE` `TR`.

| Scale | Positions | Türkiye GeoJSON bytes | Result |
| --- | ---: | ---: | --- |
| 60M | 992 | 70,580 | Passes |
| 20M | 2,131 | 114,589 | Passes |
| 10M | 3,976 | 186,118 | Passes |
| 03M | 12,282 | 507,833 | Passes, 16,455 bytes under the size limit |
| 01M | 32,098 | 1,275,489 | Fails the position and size limits |

- **Geometry.** Each scale has 81 `MultiPolygon` features at `LEVL_CODE` 3.
  Their `NUTS_ID` values are exactly the 81 İBBS level 3 codes in the #106
  crosswalk. After Turkish-aware case normalization, every `NAME_LATN` matches
  the official edition 164 label. At 03M–60M every feature is GEOS-valid, every
  ring is closed, and coordinates are finite longitude/latitude pairs inside
  Türkiye's range. Neighbours have no overlap, and the union has no interior
  gap. At 01M one neighbour pair overlaps by a negligible area. Four interior
  gaps of 0.6–1.2 km² touch `TR222`, `TR323` (two) and `TR621`.
- **Vintage.** The dataset listing dates the NUTS 2024 classification to
  01/01/2024. The release notes record that Türkiye boundaries were remade from
  OpenStreetMap data on 2025-03-11. GISCO publishes no reference date for that
  geometry. Files are corrected in place under the same names (the latest
  NUTS 2024 note is dated 2026-09-25), so only the hashes identify the snapshot.
- **Lineage.** The metadata record linked for NUTS 2024 is titled NUTS 2021 and
  stamped 2020-02-26. Its lineage cites EuroBoundaryMap v2020, GAUL 2015 and
  TurkStat, not OpenStreetMap. The documented lineage therefore contradicts the
  release note for Türkiye.
- **Reuse terms.** The
  [statistical units page](https://ec.europa.eu/eurostat/en/web/gisco/geodata/statistical-units)
  grants a "non-exclusive and non-transferable right to use and process" the
  data. The data "will not be used for commercial purposes". The source must be
  acknowledged, with "© EuroGeographics for the administrative boundaries" in
  the map legend and on the publication's introductory page. GISCO does not
  state the terms of the OpenStreetMap-derived Türkiye geometry. That data is
  normally under the ODbL, which adds attribution and share-alike conditions
  for derived databases.

**Result.** GISCO meets the geometry contract at 03M–60M, and it is the first
tested source to do so. 10M or 20M would suit a province choropleth. It does
not meet the source and licence requirement for this project's delivery. A
bundled snapshot would be redistributed under the MIT licence, which permits
commercial use. GISCO's grant is non-commercial and non-transferable. Exported
maps carry the same condition. The Türkiye geometry's source and terms are also
inconsistent across GISCO's own documents. GISCO geometry remains outside the
map export profile. The project owners must first decide either way, with
written clarification from Eurostat GISCO covering the Türkiye source and
redistribution in an open-source package. Fetching the file at run time under
the user's own acceptance of the terms avoids redistribution. It still needs
that decision, because the non-commercial condition would pass to every map a
user exports. Until then the table comparison remains the supported output.

## Reproduction

Save the endpoint responses under the names in the input table. Use a 2 MiB
per-response cap for this exact audit and at least one second between CIP
requests. The existing portal adapter spaces XLS downloads by at least six
seconds. The audit script is offline. It uses the project's `xlrd` and an
isolated `shapely==2.2.0` install for geometry QA.

```sh
python docs/verification/issue-106/audit.py /path/to/local/inputs > /tmp/regional-coverage.json
cmp /tmp/regional-coverage.json docs/verification/issue-106/evidence-2026-11-23.json
```

The comparison is byte-exact for the same source bytes and GEOS version. If a
source has changed, retain and review the new hashes, join results and
coverage differences before updating the ADR.

For the GISCO evaluation, save the four service documents and the five
level 3 files under their published names in one directory. The audit reads
the #106 crosswalk from the committed evidence and is offline. A scale passes
only when `failed_checks` is empty: the declared CRS is EPSG:4326, every
feature is level 3, codes and labels match the crosswalk, and the size,
validity, coordinate and topology checks hold. At 01M it lists `gaps`,
`limits` and `overlaps`. `tests/test_gisco_audit.py` checks that a wrong CRS,
level or label fails the verdict.

```sh
python docs/verification/issue-107/gisco_audit.py /path/to/gisco/inputs > /tmp/gisco-nuts-2024.json
cmp /tmp/gisco-nuts-2024.json docs/verification/issue-107/evidence-2026-12-07.json
```
