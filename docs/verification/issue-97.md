# Sector briefing replay

The three example packs were replayed against six pinned TÜİK files on
2026-12-02. Each returned `ok` and saved XLSX, PPTX and PDF resources in a
single manifest with two retained source files and one canonical report.

| Pack | Selected checks |
| --- | --- |
| Finance, Turkish, publication | October CPI 140.77 (2025=100), annual CPI 29.77%, seasonally adjusted unemployment 8.30%, year-over-year change −0.10 percentage points. |
| Manufacturing, English, institutional | Calendar-adjusted manufacturing change 2.59% and contribution 2.28 percentage points, September 2026, production base 2021=100. Annual 2025 export unit value index excluding gold 120.73, trade base 2015=100. |
| Local policy, Turkish, institutional | 2,911,853 male Ankara residents and 40.47% total age dependency, both for 2025. Province and frequency remain explicit. |

The renderers read back workbook evidence and sources and PowerPoint tables and
charts. Nine PDF pages and sixteen slides rendered through LibreOffice Impress
were visually inspected. The manufacturing example used a small embedded PNG
to exercise the institutional logo slot.

## Re-pin and retained replay — 2026-12-04

TÜİK republished the CPI dataflow on 2026-12-03 with November data, so the
finance example's live replay returned `snapshot_changed`. The other five
pinned files were unchanged. The CPI pin now names the current file
(`sha256:e27f5353…`). On 2026-12-04, all six examples (three sectors, two
languages) returned `ok` against live TÜİK, and their values equal the table
above. The October 2026 CPI values were not revised.

The nine official responses those builds read are retained, compressed, in
`tests/fixtures/sector_briefings` with their URLs, retrieval times and SHA-256
digests. `scripts/replay_sector_briefing.py` serves only those bytes. Run with no
network access, it produced XLSX, PPTX and PDF for all six examples. Their
report IDs, values and sources equal the live run.
`test_every_pinned_example_replays_from_the_retained_sources` runs the same
replay in CI and checks that every pin is a retained file.

On 2026-12-06 the replay was changed to keep provenance. Each source's
`retrieved_at` in the evidence, timeline and limitations is now the recorded
retrieval time of its retained response, not the time of the replay. The XLSX
and PDF renderers now date their files by the report's latest retrieval time,
as the PowerPoint and Word renderers already did. Two replays run on
2026-12-06 produced 24 byte-identical files, and none contained the replay
date. The replay summary reports the replay time separately as `replayed_at`.
The test checks each evidence time against its recorded response.

Representative-user review under the [#85 protocol](issue-85/protocol.md)
is pending. This record covers the source, claims, and repository checks.
