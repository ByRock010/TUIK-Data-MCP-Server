import os
from importlib import metadata

from pydantic import BaseModel, Field, HttpUrl, SecretStr, field_validator

PORTAL = "https://veriportali.tuik.gov.tr"
CLASSIFICATION = "https://siniflama.tuik.gov.tr"
# Additional source hosts were linked by the official homepage/search responses.
ALLOWED_HOSTS = frozenset(
    {
        "www.tuik.gov.tr",
        "veriportali.tuik.gov.tr",
        "siniflama.tuik.gov.tr",
        "databrowser2.tuik.gov.tr",
        "nip.tuik.gov.tr",
        "biruni.tuik.gov.tr",
        # The official SDMX web service; it needs a user's API key (see api_key).
        "nsiws.tuik.gov.tr",
    }
)


def _release() -> str:
    """Major.minor of the installed package, so the User-Agent cannot go stale."""
    try:
        return ".".join(metadata.version("tuik-mcp").split(".")[:2])
    except metadata.PackageNotFoundError:
        return "dev"


USER_AGENT = f"Mozilla/5.0 (compatible; tuik-mcp/{_release()}; public statistical research)"


class Settings(BaseModel):
    # Optional personal TÜİK API key (TUIK_API_KEY) for the official SDMX service.
    # Unset keeps every tool anonymous; the public and hosted profiles never set it.
    api_key: SecretStr | None = Field(default=None, max_length=512)
    # Optional indexed-search backend; unset keeps literal/portal search.
    opensearch_url: HttpUrl | None = None
    opensearch_index: str = Field(
        default="tuik-resources", max_length=255, pattern=r"^[a-z0-9][a-z0-9._-]*$"
    )
    # Searches fall back quickly when the cluster does not answer.
    opensearch_timeout_seconds: float = Field(default=5, ge=0.5, le=60)
    # Hybrid lexical + semantic ranking when the served index holds vectors (#21);
    # needs the `semantic` extra and locally cached model files.
    semantic_search: bool = True
    # Model cache shared by tuik-mcp-index --embeddings and the server.
    embedding_cache_dir: str | None = None

    timeout_seconds: float = Field(default=20, ge=1, le=60)
    attempts: int = Field(default=3, ge=1, le=3)
    min_interval_seconds: float = Field(default=0.5, ge=0, le=60)
    # TÜİK serves a "wait" page instead of a file to back-to-back table/document downloads.
    download_interval_seconds: float = Field(default=6, ge=0, le=60)
    max_response_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    parse_max_sheets: int = Field(default=16, ge=1, le=128)
    parse_max_cells: int = Field(default=200_000, ge=1, le=2_000_000)
    parse_max_uncompressed_bytes: int = Field(
        default=50 * 1024 * 1024, ge=1024, le=200 * 1024 * 1024
    )
    parse_max_pdf_pages: int = Field(default=1000, ge=1, le=5000)
    parse_max_pdf_pages_per_call: int = Field(default=5, ge=1, le=20)
    parse_max_pdf_chars_per_page: int = Field(default=200_000, ge=1000, le=1_000_000)
    parse_cache_bytes: int = Field(default=32 * 1024 * 1024, ge=1024, le=256 * 1024 * 1024)
    # Zero disables speculative downloads. Startup IDs use the same bounded queue.
    prefetch_queue_size: int = Field(default=0, ge=0, le=16)
    prefetch_resource_ids: tuple[str, ...] = Field(default=(), max_length=16)
    # inspect_tuik_data profiling budgets: rows scanned, columns profiled, tracked
    # distinct values per column and serialized column-profile bytes per response.
    inspect_max_rows: int = Field(default=100_000, ge=1, le=1_000_000)
    inspect_max_columns: int = Field(default=100, ge=1, le=1000)
    inspect_max_distinct: int = Field(default=10_000, ge=10, le=100_000)
    inspect_max_output_bytes: int = Field(default=64 * 1024, ge=8 * 1024, le=1024 * 1024)
    query_max_rows: int = Field(default=100_000, ge=1, le=1_000_000)
    query_max_cells: int = Field(default=2_000_000, ge=1, le=5_000_000)
    query_max_sort_rows: int = Field(default=50_000, ge=1, le=1_000_000)
    query_max_snapshot_bytes: int = Field(default=8 * 1024 * 1024, ge=1024, le=64 * 1024 * 1024)
    query_max_output_bytes: int = Field(default=64 * 1024, ge=1024, le=1024 * 1024)
    query_cache_bytes: int = Field(default=16 * 1024 * 1024, ge=1024, le=128 * 1024 * 1024)
    query_cursor_ttl_seconds: int = Field(default=900, ge=1, le=3600)
    # Report artifacts (#88): server-owned, immutable bundles, separate from the caches.
    # Unset keeps them in ~/.cache/tuik-mcp/artifacts.
    artifact_dir: str | None = None
    artifact_ttl_seconds: int = Field(default=24 * 3600, ge=60, le=30 * 24 * 3600)
    artifact_max_total_bytes: int = Field(
        default=256 * 1024 * 1024, ge=1024 * 1024, le=8 * 1024 * 1024 * 1024
    )
    artifact_max_file_bytes: int = Field(
        default=16 * 1024 * 1024, ge=64 * 1024, le=256 * 1024 * 1024
    )
    artifact_max_files: int = Field(default=16, ge=2, le=256)
    artifact_max_jobs: int = Field(default=2, ge=1, le=16)
    # Keep the exact source file in each bundle so every figure can be re-checked.
    artifact_retain_sources: bool = True

    @field_validator(
        "opensearch_url", "embedding_cache_dir", "artifact_dir", "api_key", mode="before"
    )
    @classmethod
    def blank_search_url_is_unset(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("prefetch_resource_ids", mode="before")
    @classmethod
    def parse_prefetch_ids(cls, value):
        if isinstance(value, str):
            return tuple(dict.fromkeys(key.strip() for key in value.split(",") if key.strip()))
        return value

    @staticmethod
    def prefetch_env() -> dict[str, str]:
        return {
            field: os.environ[f"TUIK_{field.upper()}"]
            for field in ("prefetch_queue_size", "prefetch_resource_ids")
            if f"TUIK_{field.upper()}" in os.environ
        }

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            **{
                key: os.environ[f"TUIK_{key.upper()}"]
                for key in cls.model_fields
                if f"TUIK_{key.upper()}" in os.environ
            }
        )
