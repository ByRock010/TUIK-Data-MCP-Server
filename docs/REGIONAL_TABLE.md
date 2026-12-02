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

This pilot covers the 2024 and 2025 ADNKS workbook only. The broader regional
indicators and boundary eligibility are tracked in [#107](https://github.com/ByRock010/TUIK-Data-MCP-Server/issues/107).
