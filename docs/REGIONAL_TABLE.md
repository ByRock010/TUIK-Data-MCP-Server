# Province population comparison

The local comparison pilot reads end-of-year total resident counts for all 81
provinces from the reviewed TÜİK ADNKS release. It accepts 2024 or 2025 and
joins the workbook's province names to the İBBS level 3 code list, edition 164.
The national count is a separate reference. [Population release](https://veriportali.tuik.gov.tr/tr/press/53899) ·
[Geography audit and scope](adr/0007-regional-data-and-boundaries.md)

From a checkout with `tuik-mcp` installed, select an annual period and any
province codes from the audited crosswalk. Omit `--province` to include all
81 provinces.

```sh
python scripts/regional_population.py --year 2025 --province TR100 --province TR510
tuik-mcp-artifacts show ARTIFACT_ID
tuik-mcp-artifacts export ARTIFACT_ID --to /path/to/existing/directory
```

Use the artifact ID printed by the first command. The bundle contains a CSV
comparison, the JSON result with the national reference, the code crosswalk,
and a manifest with the workbook digest and publication and retrieval dates.
Each observation records its original workbook cell. The original XLS is
retained according to the normal artifact settings. The script uses the
existing portal download pacing, a 2 MiB download cap and a bounded workbook
parser. A changed digest, unknown code, duplicate or unmatched province, or
absent published count causes an error before a bundle is saved.

## Export the 2025 province map

From the checkout, install the visualization extra and use the same
comparison command with `--map`. The map covers all 81 provinces and uses
the 2025 year-end ADNKS total resident count in persons.

```sh
python -m pip install -e '.[viz]'
python scripts/regional_population.py --year 2025 --map
tuik-mcp-artifacts export ARTIFACT_ID --to /path/to/existing/directory
```

The bundle adds `province-map.png`, `province-map.svg`, a geographic ChartSpec
with Turkish alt text and explicit population bins, and the versioned HDX
GeoJSON with its licence, source versions and digests. `population.csv`
lists the exact integer and source cell for each province and
`crosswalk.json` records the mapping between HDX and İBBS province codes.
The Türkiye total is available in `population.json` as a reference.

Read the five intervals from the legend. A true zero belongs to the lightest
bin, and unavailable observations have a hatched class. TÜİK published a
value for every province in the approved snapshot. A source digest change
requires a fresh review. The map uses attributed HDX geometry dated 2014,
with declared feature validity beginning in 2022. It ships through this
local export command. [Geography ADR](adr/0007-regional-data-and-boundaries.md) ·
[Boundary audit](verification/issue-107/ALTERNATIVES.md)
