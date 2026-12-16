import asyncio
import logging
import math
import re
import time
import zipfile
from io import BytesIO
from urllib.parse import parse_qs, quote, unquote, urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

from tuik_mcp.config import PORTAL
from tuik_mcp.identities import file_keys, search_id
from tuik_mcp.models.dataset import DownloadLink, MetadataSection, RelatedDataset, TuikResource
from tuik_mcp.models.search import Theme, TuikSearchResult
from tuik_mcp.utils.normalization import official_url, plain_text, resource_id, validate_id

from .base import HttpClient, SourceError


class SearchItem(BaseModel):
    title: str = Field(min_length=1)
    url: str = Field(min_length=1)
    type: int
    icon: str | None = None
    content: str | None = None
    date: str | None = None


class SearchPage(BaseModel):
    data: list[SearchItem]
    total: int = Field(ge=0)


class FlowCategory(BaseModel):
    name: str = Field(min_length=1)


class Flow(BaseModel):
    id: str = Field(pattern=r"^[A-Z0-9_]{1,150}\+V[0-9]+(?:\.[0-9]+){1,3}$")
    name: str = Field(min_length=1)
    description: str | None = None
    updatedAt: str | None = None
    downloadable: bool = Field(default=False, strict=True)
    category: FlowCategory | None = None
    footnotes: list[str] = Field(default_factory=list)

    @field_validator("id", mode="before")
    @classmethod
    def portal_id(cls, value):
        # The catalog moved from "DF_X+V1.0" to "DF_X,1.0"; flow: IDs keep the first form,
        # which the portal still accepts in file URLs.
        if isinstance(value, str):
            match = re.fullmatch(r"([A-Z0-9_]{1,150}),([0-9]+(?:\.[0-9]+){1,3})", value)
            if match:
                return f"{match[1]}+V{match[2]}"
        return value


class Press(BaseModel):
    id: int
    title: str
    period: str | None = None
    date: str | None = None
    content: str | None = None
    tables: list[dict] = Field(default_factory=list)
    statisticalTables: list[dict] = Field(default_factory=list)
    reports: list[dict] = Field(default_factory=list)
    metadatas: list[dict] = Field(default_factory=list)


def schema_problem(exc: ValidationError) -> str:
    """Where the first validation error is, by our model's field names and error type.

    Never echoes source values: they are untrusted and may be large."""
    error = exc.errors()[0]
    field = ".".join(str(part) for part in error["loc"]) or "<root>"
    return f"field '{field}' ({error['type']})"


def parse(model, payload, url):
    try:
        return model.model_validate(payload)
    except ValidationError as exc:
        raise SourceError(
            "malformed_response", f"TÜİK JSON has an unexpected schema: {schema_problem(exc)}", url
        ) from exc


class Entries(list):
    """The valid entries of a source list, with how many were left out and why."""

    skipped: int = 0
    problem: str | None = None


def parse_each(model, items, url) -> Entries:
    """Valid catalog entries; one malformed entry must not hide the rest of the catalog."""
    parsed = Entries()
    for item in items:
        try:
            parsed.append(model.model_validate(item))
        except ValidationError as exc:
            parsed.skipped += 1
            parsed.problem = parsed.problem or schema_problem(exc)
    if items and not parsed:
        raise SourceError(
            "malformed_response",
            f"TÜİK JSON has an unexpected schema in all {len(items)} entries: {parsed.problem}",
            url,
        )
    if parsed.skipped:
        logging.getLogger(__name__).warning(
            "tuik_entries_skipped url=%s skipped=%d total=%d problem=%s",
            url,
            parsed.skipped,
            len(items),
            parsed.problem,
        )
    return parsed


# The portal served files from /api/tr/data/downloads?t=<list>&p=...; it now also serves
# /api/tr/data/<kind>/<uuid>/download. Both are throttled bulletin file downloads.
DOWNLOAD_PATH = re.compile(
    r"/api/tr/data/(?:downloads|[a-z][a-z-]{0,39}/[A-Za-z0-9-]{1,80}/download)"
)
# Without a t parameter, the bulletin list the entry came from stands in for it, so file IDs
# stay the same when the portal changes link style.
LIST_KINDS = {"tables": "t", "statisticalTables": "i", "reports": "r"}


def envelope(payload, url):
    if (
        not isinstance(payload, dict)
        or payload.get("isError") is not False
        or "data" not in payload
    ):
        raise SourceError(
            "malformed_response", "TÜİK returned an error or unexpected JSON envelope", url
        )
    return payload["data"]


def normalize_result(item: SearchItem) -> TuikSearchResult:
    url = official_url(item.url)
    title = plain_text(item.title) or item.title
    kind = {
        1: "bulletin",
        2: "table",
        3: "metadata",
        4: "publication",
        5: "dataset",
        6: "publication",
    }.get(item.type, "unknown")
    if item.icon == "dataflow":
        kind = "dataset"
    # Download URLs change over time; downloadable tables/reports/publications get title IDs.
    stable = search_id(item.type, title) if TuikPortal.is_download(url) else None
    return TuikSearchResult(
        id=stable or resource_id(url),
        title=title,
        description=plain_text(item.content),
        resource_type=kind,
        publication_date=item.date,
        source_url=url,
    )


THROTTLE_MARKER = b"tekrar dosya indirebilirsiniz"
COUNTDOWN = re.compile(rb"\blet\s+time\s*=\s*(\d{1,3})\s*;")


def file_format(body: bytes, mime: str) -> str | None:
    if body.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "xls"
    if body.startswith(b"PK\x03\x04"):
        # Official XLS links sometimes serve OOXML with an XLS media type.
        # Inspect directory names only; never extract or decompress entries.
        try:
            with zipfile.ZipFile(BytesIO(body)) as archive:
                if {"[Content_Types].xml", "xl/workbook.xml"} <= set(archive.namelist()):
                    return "xlsx"
        except zipfile.BadZipFile:
            pass
        return "zip"
    if body.startswith(b"%PDF-"):
        return "pdf"
    if mime in {"text/csv", "application/csv"} and body:
        return "csv"
    return None


def throttle_wait(body: bytes, default: float) -> float | None:
    """Seconds to wait when TÜİK returned its download throttle page instead of a file."""
    if (
        len(body) > 64 * 1024
        or not body.lstrip()[:15].lower().startswith((b"<!doctype html", b"<html"))
        or THROTTLE_MARKER not in body
    ):
        return None
    match = COUNTDOWN.search(body)
    wait = int(match.group(1)) + 1.0 if match else default
    # The page reloads when its countdown ends; bound it so a changed page cannot stall calls.
    return min(60.0, max(1.0, wait))


class TuikPortal:
    def __init__(self, http: HttpClient):
        self.http = http
        self._download_slot = asyncio.Lock()
        self._next_download = 0.0

    async def search_page(
        self, query: str, page: int, types: list[int] | None = None
    ) -> SearchPage:
        url = f"{PORTAL}/api/tr/data/search"
        payload = await self.http.json(
            "POST",
            url,
            json={
                "text": query,
                "page": page,
                "typeIds": types or [],
                "categoryIds": [],
                "subCategoryIds": [],
                "years": [],
                "levels": [],
                "archive": False,
                "autoFilter": False,
            },
        )
        return parse(SearchPage, envelope(payload, url), url)

    async def themes(self) -> list[Theme]:
        url = f"{PORTAL}/api/tr/data/statistical-themes"
        items = envelope(await self.http.json("GET", url), url)
        if not isinstance(items, list):
            raise SourceError("malformed_response", "Expected a theme list", url)
        try:
            return [
                Theme(
                    id=item["id"], name=item["name"], source_url=f"{PORTAL}/tr/statistical-themes"
                )
                for item in items
            ]
        except (KeyError, TypeError, ValidationError) as exc:
            raise SourceError("malformed_response", "Invalid TÜİK theme", url) from exc

    async def flows(self) -> Entries:
        url = f"{PORTAL}/api/tr/dataflows"
        payload = await self.http.json("GET", url)
        if not isinstance(payload, list):
            raise SourceError("malformed_response", "Expected a dataflow list", url)
        return parse_each(Flow, payload, url)

    @staticmethod
    def flow_resource(flow: Flow) -> TuikResource:
        code, version = flow.id.rsplit("+V", 1)
        links = (
            [
                DownloadLink(
                    title=flow.name,
                    format=fmt,
                    source_url=f"{PORTAL}/api/tr/dataflows/{quote(flow.id, safe='')}/file/{fmt}",
                )
                for fmt in ("csv", "json", "xml")
            ]
            if flow.downloadable
            else []
        )
        return TuikResource(
            id="flow:" + flow.id,
            title=plain_text(flow.name) or flow.name,
            description=plain_text(flow.description),
            resource_type="dataset",
            theme=plain_text(flow.category.name) if flow.category else None,
            updated_at=flow.updatedAt,
            source_url=f"https://databrowser2.tuik.gov.tr/#/tr/tuik/TR,{code},{version}",
            download_links=links,
            available_formats=[link.format for link in links],
            notes="\n".join(flow.footnotes) or None,
        )

    @staticmethod
    def related_dataset(entry: dict) -> RelatedDataset | None:
        if entry.get("type") != "dataflow":
            return None
        if not isinstance(entry.get("url"), str):
            return None
        try:
            url = official_url(entry["url"])
            parsed = urlsplit(url)
            if parsed.hostname != "databrowser2.tuik.gov.tr" or parsed.scheme != "https":
                return None
            match = re.fullmatch(
                r"/tr/tuik/(?:categories/((?:[0-9_]+/)+))?"
                r"TR,([A-Z0-9_]{1,150}),([0-9]+(?:\.[0-9]+){1,3})",
                unquote(parsed.fragment),
            )
            if match is None:
                return None
            title = entry.get("title")
            return RelatedDataset(
                id=validate_id(f"flow:{match[2]}+V{match[3]}"),
                title=(plain_text(title) if isinstance(title, str) else None) or match[2],
                category_path=match[1].strip("/").split("/") if match[1] else [],
                source_url=url,
            )
        except (ValueError, KeyError, TypeError):
            return None

    async def press(self, resource_id: str) -> TuikResource:
        number = resource_id.split(":")[1]
        url = f"{PORTAL}/api/tr/press/{number}"
        raw = await self.http.json("GET", url)
        # A missing bulletin is HTTP 200 with isError and "Bülten bulunamadı".
        if (
            isinstance(raw, dict)
            and raw.get("isError") is True
            and "bulunamad" in str(raw.get("message", "")).casefold()
        ):
            raise SourceError("not_found", "TÜİK has no bulletin with this number", url)
        payload = envelope(raw, url)
        if payload is None:
            raise SourceError("not_found", "Bulletin not found", url)
        press = parse(Press, payload, url)
        if str(press.id) != number:
            raise SourceError("malformed_response", "Bulletin identifier mismatch", url)
        links = []
        lists = []
        entries = [
            (entry, kind) for name, kind in LIST_KINDS.items() for entry in getattr(press, name)
        ]
        for entry, kind in entries:
            if not isinstance(entry.get("url"), str):
                continue
            try:
                link = official_url(entry["url"])
                if self.is_download(link):
                    title = entry.get("title")
                    links.append(
                        DownloadLink(
                            title=(plain_text(title) if isinstance(title, str) else None)
                            or press.title,
                            source_url=link,
                            format=entry.get("type"),
                        )
                    )
                    lists.append(parse_qs(urlsplit(link).query).get("t", [kind])[0])
            except (ValueError, KeyError):
                continue
        # The same title can appear as a bulletin table (t=t) and a longer statistical
        # table (t=i); these are different files, so the list parameter is the discriminator.
        keys = file_keys([(link.title, kind) for link, kind in zip(links, lists, strict=True)])
        for link, key in zip(links, keys, strict=True):
            try:
                link.resource_id = validate_id(f"press:{number}:file:{key}")
            except ValueError:
                continue
        related = {}
        for entry in press.tables + press.statisticalTables:
            dataset = self.related_dataset(entry)
            if dataset is not None:
                existing = related.get(dataset.id)
                if existing is None or (not existing.category_path and dataset.category_path):
                    related[dataset.id] = dataset
        sections = []
        try:
            for metadata in press.metadatas:
                for group in metadata.get("data", []):
                    for item in group.get("detail", []):
                        content = plain_text(item.get("content"))
                        if content:
                            sections.append(MetadataSection(title=item["title"], content=content))
        except (TypeError, KeyError, AttributeError) as exc:
            raise SourceError("malformed_response", "Invalid bulletin metadata", url) from exc
        is_metadata = resource_id.endswith(":metadata")
        return TuikResource(
            id=resource_id,
            title=press.title + (f", {press.period}" if press.period else ""),
            description=plain_text(press.content),
            publication_date=press.date,
            resource_type="metadata" if is_metadata else "bulletin",
            source_url=f"{PORTAL}/tr/press/{number}" + ("/metadata" if is_metadata else ""),
            available_formats=sorted({link.format for link in links if link.format}),
            download_links=links,
            metadata=sections,
            related_datasets=list(related.values()),
        )

    @staticmethod
    def is_download(url: str) -> bool:
        parsed = urlsplit(url)
        return parsed.hostname == "veriportali.tuik.gov.tr" and bool(
            DOWNLOAD_PATH.fullmatch(parsed.path)
        )

    def download_delay(self, link: DownloadLink) -> float:
        portal_delay = (
            self._next_download - time.monotonic() if self.is_download(link.source_url) else 0
        )
        return max(portal_delay, self.http.download_delay())

    async def _fetch_file(self, url: str) -> httpx.Response:
        if not self.is_download(url):
            return await self.http.request("GET", url, download=True)
        # One download at a time, spaced apart; dataflow exports are not throttled upstream.
        async with self._download_slot:
            await asyncio.sleep(max(0, self._next_download - time.monotonic()))
            try:
                return await self.http.request("GET", url, download=True)
            finally:
                self._next_download = (
                    time.monotonic() + self.http.settings.download_interval_seconds
                )

    async def download(self, link: DownloadLink) -> tuple[bytes, DownloadLink]:
        attempts = self.http.settings.attempts
        for attempt in range(1, attempts + 1):
            response = await self._fetch_file(link.source_url)
            body = response.content
            fmt = file_format(body, response.headers.get("content-type", "").split(";")[0])
            if fmt is not None:
                return body, link.model_copy(
                    update={"format": fmt, "verified": True, "size_bytes": len(body)}
                )
            wait = throttle_wait(body, self.http.settings.download_interval_seconds)
            if wait is None:
                raise SourceError(
                    "unsupported_download",
                    "The source did not return a recognized table/document file",
                    link.source_url,
                )
            if attempt == attempts:
                raise SourceError(
                    "download_throttled",
                    f"TÜİK is limiting file downloads; retry in about {math.ceil(wait)} seconds",
                    link.source_url,
                )
            if self.is_download(link.source_url):
                self._next_download = max(self._next_download, time.monotonic() + wait)
            else:
                await asyncio.sleep(wait)
