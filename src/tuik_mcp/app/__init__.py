"""Optional MCP Apps view for the audited monthly labour dataflow."""

import base64
import csv
import hashlib
import io
from importlib.resources import files
from typing import Annotated, Literal

from mcp.server.fastmcp import Context, FastMCP
from pydantic import Field

from tuik_mcp.models.chart import ChartOptions
from tuik_mcp.models.query import Membership, TableQuery
from tuik_mcp.services.files import finish_worker

UI_URI = "ui://tuik/labour-explorer"
FLOW = "flow:DF_ISGUCU_AYLIK_TEMEL_ISGUCU_C+V1.0"
ADJUSTMENTS = {
    "adjusted": "Mevsim etkilerinden arındırılmış",
    "original": "Arındırılmamış",
}
GROUP_LABELS = {"total": "Toplam", "women": "Kadın", "men": "Erkek"}


def app_html() -> str:
    assets = files(__package__)
    script = assets.joinpath("explorer.js").read_text(encoding="utf-8")
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return (
        assets.joinpath("explorer.html")
        .read_text(encoding="utf-8")
        .replace("SCRIPT_HASH", digest)
        .replace("SCRIPT_SOURCE", script)
    )


def register(mcp: FastMCP) -> None:
    from tuik_mcp.server import _raise, reply, respond, service

    @mcp.resource(
        UI_URI,
        name="labour_explorer",
        mime_type="text/html;profile=mcp-app",
        meta={"ui": {"csp": {}}},
    )
    def explorer_view() -> str:
        return app_html()

    @mcp.tool(
        structured_output=False,
        meta={"ui": {"resourceUri": UI_URI, "visibility": ["model", "app"]}},
    )
    async def explore_tuik_labour(
        ctx: Context,
        adjustment: Literal["adjusted", "original"] = "adjusted",
        group: Literal["all", "total", "women", "men"] = "all",
        months: Annotated[int, Field(ge=2, le=36)] = 12,
    ):
        """Explore published monthly unemployment rates for Türkiye, ages 15+.

        Compare the total, women and men, or choose one group. Choose original
        or seasonally adjusted data and the latest 2–36 available months. The
        response includes a chart, exact plotted values and an immutable bundle
        even when the client cannot embed the optional interactive view.
        """
        groups = list(GROUP_LABELS.values()) if group == "all" else [GROUP_LABELS[group]]
        filters = {
            "Coğrafi Kapsam": "Türkiye",
            "Gözlem Sıklığı": "Aylık",
            "İstatistiksel Gösterge": "Temel İşgücü Göstergeleri",
            "İşgücü Göstergeleri": "İşsizlik Oranı (%)",
            "Temel Yaş": "15+",
            "Mevsimsel Düzeltme": ADJUSTMENTS[adjustment],
        }
        query = None
        if group == "all":
            query = TableQuery(predicates=[Membership(op="in", column="Cinsiyet", values=groups)])
        else:
            filters["Cinsiyet"] = groups[0]
        catalog = service(ctx)
        try:
            result, image = await catalog.chart(
                FLOW,
                ["Zaman"],
                ["Gözlem Değeri"],
                series="Cinsiyet",
                filters=filters,
                query=query,
                last=months,
                title="Türkiye · İşsizlik oranı (15+)",
                decimal_separator=",",
                save=True,
                chart_options=ChartOptions(series_units=["%"] * len(groups)),
            )
            payload = result.model_dump(mode="json")
            if result.artifact is not None:
                artifact_id = result.artifact.artifact_id
                content, _ = await finish_worker(
                    catalog.artifacts.read, artifact_id, "chart-data.csv"
                )
                columns, *rows = csv.reader(io.StringIO(content.decode()))
                payload.update(
                    selection_id=artifact_id,
                    selection={"adjustment": adjustment, "group": group, "months": months},
                    filters=filters,
                    query=TableQuery(
                        predicates=[Membership(op="in", column="Cinsiyet", values=groups)]
                    ),
                    frequency="Aylık",
                    table={"columns": columns, "rows": rows},
                )
        except Exception as exc:
            return reply(await respond(_raise(exc)))
        return reply(payload, image)
