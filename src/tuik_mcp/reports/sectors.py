"""Pinned example ReportSpecs for the first sector reporting packs."""

from typing import Literal

from tuik_mcp.models.report import Language, ReportSpec, ThemePreset
from tuik_mcp.observations import RECIPES
from tuik_mcp.observations.workbooks import WORKBOOK_RECIPES

Sector = Literal["finance", "manufacturing", "local_policy"]
CPI = "cpi-main-groups"
LABOUR = "labour-monthly-core"
TRADE = "trade-export-unit-value-gold-excluded"
DEPENDENCY = "population-age-dependency"
INDUSTRY = "industrial-change-2026-09"
POPULATION = "population-2025"
RESOURCES = {r.id: r.resource_ids[0] for r in (*RECIPES, *WORKBOOK_RECIPES)}
PINS = {
    CPI: "e27f53530a29a00a1785fd7bbe0f66119e421d6f376fddd1d23e203cc90f9a28",
    LABOUR: "218eec03a992e056fa691189937095a6bd517bde4faff8fba0284df285b99087",
    TRADE: "38027a6a4c1f5fc9365371a44a6f0c087ea635dd57f013fdd4dac3fff45b9d9f",
    DEPENDENCY: "3a0016e8ffa265086e8cba80e5f73992976f3c7372b48c4e244335315d82de78",
    **{r.id: r.sha256 for r in WORKBOOK_RECIPES if r.id in (INDUSTRY, POPULATION)},
}
EXAMPLES = {r.id: dict(r.example) for r in RECIPES if r.id in PINS}
TITLES = {
    "finance": ("Fiyatlar ve işgücü", "Prices and labour"),
    "manufacturing": ("İmalat ve dış ticaret", "Manufacturing and trade"),
    "local_policy": (
        "Ankara ili nüfusu ve yaş bağımlılığı",
        "Ankara province population and age dependency",
    ),
}
SCOPE = {
    "finance": (
        "Ulusal aylık TÜFE endeksi, yıllık enflasyon ve mevsim etkisinden arındırılmış işsizlik. "
        "Endeks düzeyi, yüzde ve yüzde puan ayrıdır. İl verisi veya "
        "ileriye dönük tahmin kapsam dışıdır.",
        "National monthly CPI, annual inflation and seasonally adjusted unemployment. "
        "Index levels, percentages and percentage points are distinct. Provincial data and "
        "forecasts are outside this pack.",
    ),
    "manufacturing": (
        "İmalat değişimi ve katkısı takvim etkisinden arındırılmış 2021 bazlı seriden gelir. "
        "İhracat birim değer endeksi 2015 bazlıdır. Ay ve yıl ile "
        "arındırılmış ve orijinal serileri ayrı tut. "
        "İhracat tutarı, firma tahmini ve eşdeğer orijinal "
        "imalat serisi bu paketin kapsamı dışındadır.",
        "The manufacturing change and contribution come from the "
        "calendar-adjusted 2021-base series. "
        "The export unit value index uses a 2015 base. Keep monthly and annual data "
        "and adjusted and original series distinct. "
        "Export amounts, company forecasts and an equivalent original "
        "manufacturing series are outside this pack.",
    ),
    "local_policy": (
        "Ankara ili için yıllık yaş bağımlılığı ve erkek yerleşik nüfus. "
        "İl, İBBS bölgesi veya ilçe değildir. Aylık il işsizliği ve "
        "yayınlanmamış bölge kırılımları kapsam dışıdır.",
        "Annual age dependency and male resident population for Ankara province. "
        "Province, NUTS region and district are distinct. Monthly provincial unemployment and "
        "unpublished regional breakdowns are outside this pack.",
    ),
}


def sector_spec(sector: Sector, language: Language, preset: ThemePreset) -> ReportSpec:
    translation = int(language == "en")

    def item(key, recipe, filters, tr, en, **selection):
        return {
            "key": key,
            "resource_id": RESOURCES[recipe],
            "filters": filters,
            "snapshot_id": "sha256:" + PINS[recipe],
            "label": en if language == "en" else tr,
            **selection,
        }

    if sector == "finance":
        cpi = EXAMPLES[CPI]
        labour = EXAMPLES[LABOUR]
        rows = [
            item(
                "cpi", CPI, cpi, "TÜFE endeksi", "CPI index", kind="observation", period="2026-10"
            ),
            item(
                "inflation",
                CPI,
                cpi
                | {"Endeks-Değişim": "Bir önceki yılın aynı ayına göre (yıllık) değişim oranı (%)"},
                "Yıllık TÜFE değişimi",
                "Annual CPI change",
                kind="observation",
                period="2026-10",
            ),
            item(
                "unemployment",
                LABOUR,
                labour,
                "Arındırılmış işsizlik oranı",
                "Seasonally adjusted unemployment rate",
                kind="observation",
                period="2026-10",
            ),
            item(
                "rate_gap",
                LABOUR,
                labour,
                "Arındırılmış işsizlik oranı",
                "Seasonally adjusted unemployment rate",
                kind="calculation",
                operation="pp_difference",
                basis="same_period_previous_year",
                period="2026-10",
            ),
        ]
        trend = item(
            "trend",
            CPI,
            cpi,
            "TÜFE endeksi",
            "CPI index",
            kind="series",
            period_from="2026-01",
            period_to="2026-10",
        )
    elif sector == "manufacturing":
        trade = EXAMPLES[TRADE]
        rows = [
            item(
                "industry_change",
                INDUSTRY,
                {"İstatistiksel Gösterge": "Yıllık değişim (%)"},
                "Takvim etkisinden arındırılmış imalat yıllık değişimi",
                "Calendar-adjusted annual manufacturing change",
                kind="observation",
                period="2026-09",
            ),
            item(
                "industry_contribution",
                INDUSTRY,
                {"İstatistiksel Gösterge": "Yıllık değişime etki (yüzde puan)"},
                "Takvim etkisinden arındırılmış imalatın katkısı",
                "Calendar-adjusted manufacturing contribution",
                kind="observation",
                period="2026-09",
            ),
            item(
                "trade",
                TRADE,
                trade,
                "Altın hariç ihracat birim değer endeksi",
                "Export unit value index excluding gold",
                kind="observation",
                period="2025",
            ),
        ]
        trend = item(
            "trend",
            TRADE,
            trade,
            "Altın hariç ihracat birim değer endeksi",
            "Export unit value index excluding gold",
            kind="series",
            period_from="2021",
            period_to="2025",
        )
    else:
        dependency = EXAMPLES[DEPENDENCY]
        rows = [
            item(
                "population",
                POPULATION,
                {},
                "Ankara ili erkek nüfusu",
                "Ankara province male population",
                kind="observation",
                period="2025",
                decimals=0,
            ),
            item(
                "dependency",
                DEPENDENCY,
                dependency,
                "Ankara ili yaş bağımlılık oranı",
                "Ankara province age dependency ratio",
                kind="observation",
                period="2025",
            ),
        ]
        trend = item(
            "trend",
            DEPENDENCY,
            dependency,
            "Ankara ili yaş bağımlılık oranı",
            "Ankara province age dependency ratio",
            kind="series",
            period_from="2021",
            period_to="2025",
        )
    keys = [row["key"] for row in rows]
    return ReportSpec.model_validate(
        {
            "language": language,
            "title": TITLES[sector][translation],
            "theme": {
                "preset": preset,
                "header": ("Sektör bülteni", "Sector briefing")[translation],
            },
            "evidence": [*rows, trend],
            "sections": [
                {"kind": "summary", "findings": [{"evidence": [key]} for key in keys]},
                {"kind": "table", "table": {"rows": keys}},
                {"kind": "chart", "chart": {"series": ["trend"]}},
            ],
        }
    )
