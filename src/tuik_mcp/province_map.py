"""A static choropleth of the audited 2025 Turkish province population."""

import gzip
import hashlib
import io
import json
import re
from bisect import bisect_right
from datetime import datetime
from html import escape
from importlib.resources import files
from math import cos, radians
from typing import Literal

from pydantic import BaseModel, Field

from tuik_mcp.artifacts import PendingFile
from tuik_mcp.charts import MAX_RENDER_BYTES, RENDER_LOCK, palette_png
from tuik_mcp.models.chart import ChartSpec, ChartSpecSeries

YEAR = 2025
PROVINCES = 81
MAX_GEOMETRY_BYTES = 512 * 1024
MAX_POSITIONS = 25_000
DATA = files("tuik_mcp").joinpath("data")
BOUNDARY = "hdx-tur-adm1-v01"
BREAKS = (0, 250_000, 500_000, 1_000_000, 2_000_000)
COLORS = ("#deebf7", "#9ecae1", "#539ccc", "#2166ac", "#08306b")
NO_DATA = "#eeeeee"
LABEL_POSITIONS = {
    "TR100": (29.03, 41.37),
    "TR310": (27.20, 38.08),
    "TR510": (32.66, 39.90),
    "TR611": (30.38, 36.83),
    "TRC21": (40.22, 37.97),
    "TRB21": (43.53, 38.78),
}


class PopulationBin(BaseModel):
    minimum: int = Field(ge=0)
    maximum: int | None
    label: str
    color: str


class ProvinceMapSpec(ChartSpec):
    schema_version: Literal["tuik.province-map/1"] = "tuik.province-map/1"
    chart: Literal["choropleth"] = "choropleth"
    geography: Literal["İBBS level 3"] = "İBBS level 3"
    period: Literal[2025] = YEAR
    boundary_version: str
    boundary_sha256: str
    ibbs3: list[str] = Field(min_length=PROVINCES, max_length=PROVINCES)
    bins: list[PopulationBin]
    no_data_color: str = NO_DATA
    no_data_hatch: str = "///"
    no_data_label: str = "Eksik veya gizli veri"


def read_boundaries():
    metadata = json.loads(DATA.joinpath(f"{BOUNDARY}.json").read_text(encoding="utf-8"))
    with DATA.joinpath(f"{BOUNDARY}.geojson.gz").open("rb") as compressed:
        with gzip.GzipFile(fileobj=compressed) as stream:
            payload = stream.read(MAX_GEOMETRY_BYTES + 1)
    if len(payload) > MAX_GEOMETRY_BYTES:
        raise ValueError("The province geometry exceeds the 512 KiB budget.")
    if hashlib.sha256(payload).hexdigest() != metadata["payload_sha256"]:
        raise ValueError("The province geometry differs from the verified HDX snapshot.")
    features = json.loads(payload)["features"]
    if len(features) != PROVINCES or metadata["positions"] > MAX_POSITIONS:
        raise ValueError("The HDX snapshot must cover 81 provinces within 25,000 positions.")
    return metadata, payload, features


def number(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def make_spec(
    features: list[dict],
    rows: list[dict],
    metadata: dict,
    *,
    resource_id: str,
    source_url: str,
    retrieved_at: datetime,
    snapshot_id: str,
) -> ProvinceMapSpec:
    codes = [feature["properties"]["ibbs3"] for feature in features]
    by_code = {row["ibbs3"]: row for row in rows}
    if (
        len(rows) != PROVINCES
        or len(codes) != PROVINCES
        or len(set(codes)) != PROVINCES
        or "TR" in by_code
        or set(codes) != by_code.keys()
    ):
        raise ValueError(
            "The map needs one verified value or gap for each of the 81 province codes."
        )

    names = [feature["properties"]["label"] for feature in features]
    values = []
    for code in codes:
        row = by_code[code]
        value = row["population"]
        if row["status"] == "valid":
            if type(value) is not int or not 0 <= value <= 100_000_000:
                raise ValueError(f"Invalid annual province population for {code}.")
        elif row["status"] not in {"missing", "confidential"} or value is not None:
            raise ValueError(f"Invalid province coverage status for {code}.")
        values.append(value)

    bins = []
    for index, (lower, color) in enumerate(zip(BREAKS, COLORS, strict=True)):
        upper = BREAKS[index + 1] - 1 if index + 1 < len(BREAKS) else None
        label = (
            f"{number(lower)}–{number(upper)}" if upper is not None else f"{number(lower)} ve üzeri"
        )
        bins.append(PopulationBin(minimum=lower, maximum=upper, label=label, color=color))
    title = "Türkiye’de illere göre nüfus"
    available = [
        (value, name) for value, name in zip(values, names, strict=True) if value is not None
    ]
    missing = values.count(None)
    alt = f"{title}, 2025 yıl sonu. 81 ilden {len(available)}’inde yayımlanmış sayı var."
    if available:
        highest, name = max(available)
        alt += f" En yüksek nüfus {name} ilinde, {number(highest)} kişi."
    if missing:
        alt += f" Eksik veya gizli veri olan {missing} il taralı gösterilir."
    return ProvinceMapSpec(
        theme="publication",
        title=title,
        x_columns=["ibbs3"],
        x_labels=names,
        x_order="source",
        ibbs3=codes,
        series=[
            ChartSpecSeries(
                name="Yıl sonu nüfusu",
                column="population",
                values=values,
                states=["missing" if value is None else "ok" for value in values],
            )
        ],
        unit="kişi",
        unit_source="source_metadata",
        resource_id=resource_id,
        source_url=source_url,
        retrieved_at=retrieved_at,
        snapshot_id=snapshot_id,
        source_note="TÜİK ADNKS 2025; HDX COD-AB v01, CC BY 3.0 IGO, 500 m sadeleştirme.",
        alt_text=alt,
        boundary_version=metadata["version"],
        boundary_sha256=metadata["payload_sha256"],
        bins=bins,
    )


def render_map(spec: ProvinceMapSpec, features: list[dict], metadata: dict):
    if [feature["properties"]["ibbs3"] for feature in features] != spec.ibbs3:
        raise ValueError("The supplied province geometry is not ordered like the chart spec.")
    try:
        from matplotlib import rc_context
    except ImportError as exc:
        raise ValueError("The province map needs matplotlib. Install tuik-mcp with [viz].") from exc

    with (
        RENDER_LOCK,
        rc_context({"font.family": "DejaVu Sans", "svg.fonttype": "none", "path.simplify": False}),
    ):
        outputs = draw_map(spec, features, metadata)
    for fmt, content in outputs.items():
        if len(content) > MAX_RENDER_BYTES[fmt]:
            raise ValueError(f"The province map {fmt.upper()} exceeds the chart byte budget.")
    return outputs


def draw_map(spec, features, metadata):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.patches import Patch, PathPatch
    from matplotlib.path import Path
    from matplotlib.patheffects import Normal, Stroke

    figure = Figure(figsize=(11, 6.0), dpi=140, facecolor="white")
    canvas = FigureCanvasAgg(figure)
    axis = figure.add_axes((0.035, 0.24, 0.93, 0.62))
    axis.set_aspect(1 / cos(radians(39)))
    # Fixed view covers the entire audited Türkiye snapshot and its islands.
    axis.set(xlim=(25.65, 44.95), ylim=(35.75, 42.25))
    axis.set_axis_off()
    values = spec.series[0].values
    breakpoints = [item.minimum for item in spec.bins]
    for feature, value in zip(features, values, strict=True):
        geometry = feature["geometry"]
        coordinates = geometry["coordinates"]
        polygons = [coordinates] if geometry["type"] == "Polygon" else coordinates
        rings = [ring for polygon in polygons for ring in polygon]
        points = [point for ring in rings for point in ring]
        commands = [
            command
            for ring in rings
            for command in [Path.MOVETO] + [Path.LINETO] * (len(ring) - 2) + [Path.CLOSEPOLY]
        ]
        absent = value is None
        color = (
            spec.no_data_color if absent else spec.bins[bisect_right(breakpoints, value) - 1].color
        )
        province = feature["properties"]
        axis.add_patch(
            PathPatch(
                Path(points, commands),
                gid=province["ibbs3"],
                facecolor=color,
                edgecolor="#536277" if absent else "#ffffff",
                linewidth=0.48,
                hatch=spec.no_data_hatch if absent else None,
            )
        )
        if province["ibbs3"] in LABEL_POSITIONS:
            axis.text(
                *LABEL_POSITIONS[province["ibbs3"]],
                province["label"],
                fontsize=8.5,
                fontweight="bold",
                color="#15243b",
                ha="center",
                path_effects=[Stroke(linewidth=2.6, foreground="white"), Normal()],
            )

    figure.text(0.055, 0.937, spec.title, size=23, weight="bold", color="#15243b")
    figure.text(0.055, 0.888, "2025 yıl sonu · ADNKS · kişi", size=12, color="#35455b")
    handles = [Patch(facecolor=item.color, label=item.label) for item in spec.bins]
    handles.append(
        Patch(
            facecolor=spec.no_data_color,
            edgecolor="#536277",
            hatch=spec.no_data_hatch,
            label=spec.no_data_label,
        )
    )
    figure.legend(
        handles=handles,
        loc="center left",
        bbox_to_anchor=(0.047, 0.201),
        ncols=3,
        frameon=False,
        fontsize=9.5,
        columnspacing=2.4,
        title="İl nüfusu (kişi)",
        alignment="left",
    )
    figure.text(
        0.055,
        0.090,
        "Nüfus kaynağı: TÜİK, ADNKS 2025 · veriportali.tuik.gov.tr/tr/press/53899",
        size=8.6,
        color="#35455b",
        url=spec.source_url,
    )
    figure.text(
        0.055,
        0.059,
        f"Sınırlar: {metadata['dataset']} · {metadata['credit']}",
        size=8.3,
        color="#35455b",
        url=metadata["source_url"],
    )
    figure.text(
        0.055,
        0.029,
        "CC BY 3.0 IGO · 500 m sadeleştirme · sınır geometrisi: 30.03.2014",
        size=8.3,
        color="#35455b",
        url=metadata["license_url"],
    )
    svg = io.BytesIO()
    figure.savefig(svg, format="svg", metadata={"Title": spec.title, "Description": spec.alt_text})
    svg_text = svg.getvalue().decode()
    svg_text = svg_text.replace("</title>", f"</title>\n <desc>{escape(spec.alt_text)}</desc>", 1)
    labels = {
        code: f"{name} · {number(int(value))} kişi"
        if value is not None
        else f"{name} · {spec.no_data_label}"
        for code, name, value in zip(spec.ibbs3, spec.x_labels, values, strict=True)
    }
    svg_text = re.sub(
        r'<g id="(TR[A-Z0-9]{3})">',
        lambda match: f"{match[0]}<title>{escape(labels[match[1]])}</title>",
        svg_text,
    )
    canvas.draw()
    width, height = canvas.get_width_height()
    return {"png": palette_png(canvas.buffer_rgba(), width, height), "svg": svg_text.encode()}


def map_files(rows, *, resource_id, source_url, retrieved_at, snapshot_id):
    metadata, payload, features = read_boundaries()
    spec = make_spec(
        features,
        rows,
        metadata,
        resource_id=resource_id,
        source_url=source_url,
        retrieved_at=retrieved_at,
        snapshot_id=snapshot_id,
    )
    outputs = render_map(spec, features, metadata)
    return [
        PendingFile(
            name="province-map.png", role="output", mime_type="image/png", content=outputs["png"]
        ),
        PendingFile(
            name="province-map.svg",
            role="output",
            mime_type="image/svg+xml",
            content=outputs["svg"],
        ),
        PendingFile(
            name="chart-spec.json",
            role="data",
            mime_type="application/json",
            content=spec.model_dump_json(indent=2).encode(),
        ),
        PendingFile(
            name="boundary.json",
            role="data",
            mime_type="application/json",
            content=json.dumps(metadata, indent=2).encode(),
        ),
        PendingFile(
            name="province-boundaries.geojson",
            role="data",
            mime_type="application/geo+json",
            content=payload,
        ),
    ], metadata
