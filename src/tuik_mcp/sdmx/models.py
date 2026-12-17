"""Response contract for the optional, key-based TÜİK SDMX route."""

from typing import Literal

from pydantic import Field

from tuik_mcp.models.common import Provenance


class SdmxResponse(Provenance):
    schema_version: Literal["tuik.sdmx/1"] = "tuik.sdmx/1"
    status: Literal["catalog", "structure", "codes", "ok", "empty"]
    message: str
    dataflow: str | None = None
    version: str | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    dsd: str | None = None
    dataflows: list[dict] = Field(default_factory=list)
    dimensions: list[dict] = Field(default_factory=list)
    time_dimension: str | None = None
    attributes: list[dict] = Field(default_factory=list)
    dimension: str | None = None
    codes: list[dict] = Field(default_factory=list)
    request_url: str | None = None
    filters: dict[str, list[dict]] = Field(default_factory=dict)
    start_period: str | None = None
    end_period: str | None = None
    last_n: int | None = None
    snapshot_id: str | None = None
    constant_dimensions: dict[str, str] = Field(default_factory=dict)
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, str]] = Field(default_factory=list)
    code_labels: dict[str, dict[str, str]] = Field(default_factory=dict)
    filtered_locally: bool = False
    total: int = 0
    offset: int = 0
    next_offset: int | None = None
    complete: bool = False
