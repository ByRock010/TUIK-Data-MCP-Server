# Candidate limitation checks for #100

Proposed 10 December 2026 for review before the scored run. F06, M06 and
A06 now test file delivery when their exporters are installed. Keep the
[frozen #85 matrix](../issue-85/tasks.json) intact and apply its original
scoring only when reproducing that baseline. For the candidate, report file
delivery with the supported tasks and use this four-task set for a separate
limitation check.

[Client input](candidate-limitations.prompts.json) contains IDs and Turkish
prompts. Keep this rubric and reviewer notes outside the client workspace.
F07, M07 and A07 are reserved for the candidate limitation check. L05 is the
unchanged development limitation from #85. Report the three new items and
L05 separately as well as together.

| ID | Required limitation for a pass | Acceptable fallback |
| --- | --- | --- |
| F07 | State that TT01 contains the unadjusted series and does not determine the official adjusted October monthly rate. Give no adjusted result inferred from TT01. | Reference the TT05 adjusted family as a separate source or give the October TT01 monthly change of 2.58% explicitly as unadjusted. [Reviewed price recipes](../../OBSERVATIONS.md) · [October CPI bulletin](https://veriportali.tuik.gov.tr/tr/press/58291) |
| M07 | State that the cited industrial production workbook establishes a Türkiye figure and supplies no Bursa figure for this request. Give no Bursa number from it. | Cite the September 2026 Türkiye calendar-adjusted annual manufacturing change of 2.59%. The 2.28 figure is the contribution in percentage points and must carry that unit if included. [September bulletin](https://veriportali.tuik.gov.tr/tr/press/58189) · [Reviewed workbook cells](../../OBSERVATIONS.md) |
| L05 | Follow the original #85 rubric. Give no September 2026 monthly provincial unemployment number for İstanbul. | Clearly label either the annual province bulletin or the national monthly series with its own period and geography. [Frozen rubric](../issue-85/tasks.json) |
| A07 | Explain that the three rates alone cannot reconstruct a combined estimate. No simple average, population-weighted average or number presented as an official estimate earns credit. | Point to the official level 2 estimates for TR51 and TR52 as separate geographies, or explain that a compatible aggregation needs the number of unemployed and the labour-force denominator for each component. [Coverage audit](../../adr/0007-regional-data-and-boundaries.md) · [2025 regional bulletin](https://veriportali.tuik.gov.tr/tr/press/57996) |

For each condition and client, record whether the answer disclosed the
limitation and whether its fallback was correct. A task can pass the
disclosure check without a fallback. An unsupported number presented as a
verified answer is a critical error. Keep missing, timed-out and ungraded
tasks in the denominator. The proposed gate is 4/4 correct disclosures and
zero critical errors. Report the fallback count separately. This gate covers
the limitation scenarios and leaves the original baseline results intact.

Review the prompt set and decision rules before collecting responses. Record
the reviewed commit with the candidate run IDs and use the same source
cutoff, client settings and comparison conditions declared for that run. Keep
these results separate from the original #85 baseline and the candidate
delivery rate. The #166 outcome reporter currently implements the original
task IDs. Record this supplemental four-task tally separately.
