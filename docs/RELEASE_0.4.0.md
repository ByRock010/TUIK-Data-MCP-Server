# v0.4.0 release readiness

Updated 2026-12-04 (Europe/Istanbul). The package and changelog are prepared as
**0.4.0** from `develop` at `7915f8c` (#149). This records candidate acceptance.
Protected promotion, the live recovery run, tagging and publication remain
separate steps.

## Gates

| Gate | Candidate state | Evidence |
| --- | --- | --- |
| Offline suite | Passed | 1,113 passed, 27 skipped, 10 deselected; Ruff lint/format; 28 Node policy tests |
| GitHub CI on `develop` | Green on every merged PR | Python 3.12/3.13, Docker, branch policy, OpenSearch integration and package installation |
| Clean wheel install | Passed | Core and `viz` profiles on Python 3.12: version 0.4.0, 15 tools, packaged assets ([record](verification/v0.4.0-candidate-2026-12-03.md)) |
| Optional renderers | Passed | `viz,pdf-out,pptx-out,docx-out` wheel install on Python 3.13 imports all report renderers |
| Doctor | Passed | `tuik-mcp-doctor --json` on the clean core install reports `ok: true` |
| Live TÜİK contracts | Passed (review) | In the #150 review, the installed 0.4.0 wheel exposed 15 tools and all 10 live TÜİK tests passed; the preparation environment itself cannot reach TÜİK |
| Full live MCP smoke | Passed | All 15 tools and eight search probes on the #150 merge ([record](VERIFICATION.md#live-promotion-verification--2026-12-04)) |
| Release preparation | Merged | #150 passed review and CI and merged into `develop` as `e5d569f` |
| Publication | Pending | #152 promotes `develop` to `master`; annotated tag, release and #37 recovery follow |

## Before promotion: live verification

From a machine that reaches TÜİK, on this preparation commit:

```bash
python -m pip install -e '.[dev,viz,pdf-out,pptx-out,docx-out]'
python -m pytest -m live -q
TUIK_MIN_INTERVAL_SECONDS=2 python scripts/live_smoke.py --output /tmp/v0.4.0-live-smoke.json
```

The smoke must report the 15 tools of `EXPECTED_TOOLS` (#148) and finish every
search probe. The package defaults are 0.5 seconds between requests and 6
seconds between downloads; the smoke above sets a 2-second request interval
explicitly, as the earlier release smokes did, and keeps the 6-second download
interval.
Record the commands, versions and outcome in `docs/VERIFICATION.md`. If the
weekly live contracts flag an upstream change, fix it in a topic PR first.

## Promotion and publication

1. Merge this preparation PR into `develop` after CI and one approval.
2. Open `develop` → `master` and merge with a **merge commit**.
3. Tag the merge commit on `master` and push the tag:

   ```bash
   git switch master && git pull
   git tag -a v0.4.0 -m "v0.4.0"
   git push origin v0.4.0
   ```

4. Build the wheel and sdist from the tag and attach them, with
   [the release notes](releases/v0.4.0.md), to a GitHub release.
5. Run **Weekly upstream contracts** on `master` (workflow_dispatch). A
   successful run is the recovery that closes #37. The last scheduled run
   (2026-11-30) failed on the v0.3.0 `master`, whose category-path assertion was
   fixed on `develop` by #122.
6. Close the `v0.4.0` milestone after publication.

## Scope and open items

The release notes list what ships. These stay open and are not claimed:

- #97 / PR #145, sector briefing packs (waiting for review);
- #100, multi-client release benchmark;
- #103, institutional issuer and interactive client checks for the hosted pilot;
- #107, province choropleth (needs a licensed, dated boundary source; the table
  comparison ships);
- #108, the Microsoft 365 round trip.
