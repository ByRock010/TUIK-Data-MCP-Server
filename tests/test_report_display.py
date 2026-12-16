"""Reader-facing display rules shared by every report renderer."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from tuik_mcp.observations import RECIPES
from tuik_mcp.observations.workbooks import WORKBOOK_RECIPES
from tuik_mcp.reports.templates import moment, release, short_id, span, status_label


def test_every_recipe_note_has_a_turkish_translation():
    for recipe in (*RECIPES, *WORKBOOK_RECIPES):
        assert len(recipe.notes_tr) == len(recipe.notes), recipe.id


def test_times_and_statuses_read_cleanly():
    first = datetime(2026, 12, 16, 21, 21, 21, 922991, tzinfo=UTC)
    assert moment(first) == "2026-12-16 21:21 UTC"
    istanbul = timezone(timedelta(hours=3))
    assert moment(first.astimezone(istanbul)) == "2026-12-16 21:21 UTC"
    assert span(first, first) == "2026-12-16 21:21 UTC"
    # Within one minute, seconds tell the two retrievals apart.
    assert span(first, first + timedelta(seconds=8)) == "2026-12-16 21:21:21 – 21:21:29 UTC"
    assert span(first, first + timedelta(minutes=2)) == (
        "2026-12-16 21:21 UTC – 2026-12-16 21:23 UTC"
    )
    assert release("2026-02-09T10:00:00") == "2026-02-09 10:00"
    assert release("2026-02-09T00:00:00") == "2026-02-09"
    assert release(None) is None
    assert status_label("valid", "tr") == "geçerli"
    assert status_label("missing", "en") == "missing"


@pytest.mark.parametrize(
    "value",
    [
        "obs:b964bd634436d72f36376f424cdd7587b234252fece0d45869594dff8f848609",
        "obs:3a0016e8ffa26508:1313",
        "calc:4272af43a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2:2026-03",
    ],
)
def test_short_ids_keep_their_distinguishing_end(value):
    shown = short_id(value)
    assert len(shown) <= 24
    assert value.startswith(shown.split("…")[0]) and value.endswith(shown.split("…")[-1])


def test_short_ids_leave_short_ids_alone():
    assert short_id("obs:97826805e9610a7c:8") == "obs:97826805e9610a7c:8"
    assert short_id(None) == ""


def test_chart_ticks_are_round_and_evenly_spaced():
    pytest.importorskip("reportlab")
    from tuik_mcp.reports.pdf import nice_ticks, tick_label

    for low, high in [(40.36, 42.11), (-3.2, 5.1), (0, 3_115_682), (99.95, 100.05)]:
        ticks, decimals = nice_ticks(low, high)
        steps = {round(b - a, 9) for a, b in zip(ticks, ticks[1:], strict=False)}
        assert len(steps) == 1 and ticks[0] <= low and ticks[-1] >= high
    ticks, decimals = nice_ticks(40.36, 42.11)
    assert [tick_label(t, decimals, "tr", True) for t in ticks] == [
        "%40,0",
        "%40,5",
        "%41,0",
        "%41,5",
        "%42,0",
        "%42,5",
    ]
    assert tick_label(-2.5, 1, "tr", True) == "-%2,5"
    assert tick_label(-2.5, 1, "en", True) == "-2.5%"
    assert tick_label(1_000_000, 0, "tr", False) == "1.000.000"
