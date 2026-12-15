"""Bounded downloads and parsed snapshots shared by table/document tools."""

import asyncio
import hashlib
import json
import logging
from collections import OrderedDict
from collections.abc import Iterable
from contextlib import suppress
from contextvars import Context
from dataclasses import dataclass
from datetime import datetime

from anyio import CancelScope
from pydantic import TypeAdapter

from tuik_mcp.cache import BytesTTLCache, MemoryTTLCache
from tuik_mcp.clients.base import SourceError
from tuik_mcp.clients.tuik_portal import TuikPortal
from tuik_mcp.models.common import now
from tuik_mcp.models.dataset import DownloadLink
from tuik_mcp.parsers.limits import ParseLimits
from tuik_mcp.parsers.models import ParsedDocument, ParsedTable, TableProfile
from tuik_mcp.parsers.profile import InspectLimits, profile_table
from tuik_mcp.parsers.query import QueryLimits
from tuik_mcp.services.parsing import parse_document_source, parse_source

TABLES = TypeAdapter(list[ParsedTable])
PROFILE = TypeAdapter(tuple[list[str], TableProfile])
LOG = logging.getLogger(__name__)
SNAPSHOT_TTL = 3600


async def finish_worker(function, *args, **kwargs):
    """Cancellation cannot kill a thread: retain the parse slot until it finishes."""
    task = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # Hosted MCP closes an AnyIO transport cancel scope on disconnect. Shield
        # the wait from repeated level cancellation while the real worker settles.
        with CancelScope(shield=True):
            while not task.done():
                try:
                    await asyncio.shield(task)
                except asyncio.CancelledError:
                    continue
                except Exception:
                    break
        if not task.cancelled():
            task.exception()  # Consume failures from a worker whose caller was cancelled.
        raise


@dataclass(frozen=True)
class DownloadedFile:
    body: bytes
    link: DownloadLink
    retrieved_at: datetime
    digest: str


class FileStore:
    def __init__(self, portal: TuikPortal, *, cache_profiles: bool = True):
        self.portal = portal
        self.cache_profiles = cache_profiles
        self.limits = ParseLimits.from_settings(portal.http.settings)
        self.inspect = InspectLimits.from_settings(portal.http.settings)
        self.scan = QueryLimits.from_settings(portal.http.settings)
        self.cache = BytesTTLCache(portal.http.settings.parse_cache_bytes)
        self.metadata = MemoryTTLCache(max_entries=256)
        # Retained-source replays supply the original retrieval time.
        self.clock = now
        self._download_lock = asyncio.Lock()
        self._parse_lock = asyncio.Lock()
        self._queue_size = portal.http.settings.prefetch_queue_size
        self._prefetch_metadata = MemoryTTLCache(max_entries=16)
        self._pending: OrderedDict[str, DownloadLink] = OrderedDict()
        self._foreground = 0
        self._prefetch_id: str | None = None
        self._prefetch_task: asyncio.Task[DownloadedFile | None] | None = None
        self._prefetch_timer: asyncio.TimerHandle | None = None
        self._prefetch_hits = self._prefetch_misses = 0
        self._closed = False

    def _cached_file(self, metadata, *, touch: bool = True) -> DownloadedFile | None:
        if metadata is None:
            return None
        verified, retrieved_at, digest = metadata
        body = self.cache.get("body:" + digest, touch=touch)
        return None if body is None else DownloadedFile(body, verified, retrieved_at, digest)

    def _retain(self, resource_id: str, file: DownloadedFile, *, speculative: bool) -> None:
        key = "body:" + file.digest
        self.cache.set(key, file.body, SNAPSHOT_TTL, speculative=speculative)
        if speculative and self.cache.get(key, touch=False) is None:
            return
        metadata = self._prefetch_metadata if speculative else self.metadata
        metadata.set(resource_id, (file.link, file.retrieved_at, file.digest), SNAPSHOT_TTL)

    def _on_demand_snapshot(self, resource_id: str) -> DownloadedFile | None:
        file = self._cached_file(self.metadata.get(resource_id))
        if file is not None:
            return file
        file = self._cached_file(self._prefetch_metadata.get(resource_id))
        if file is not None:
            self._prefetch_hits += 1
            ttl = self._prefetch_metadata.remaining_ttl(resource_id)
            self.metadata.set(resource_id, (file.link, file.retrieved_at, file.digest), ttl)
        return file

    async def _fetch(
        self, resource_id: str, link: DownloadLink, *, speculative: bool
    ) -> DownloadedFile:
        body, verified = await self.portal.download(link)
        file = DownloadedFile(body, verified, self.clock(), hashlib.sha256(body).hexdigest())
        self._retain(resource_id, file, speculative=speculative)
        return file

    async def download(self, resource_id: str, link: DownloadLink) -> DownloadedFile:
        # Stable IDs identify a one-hour snapshot, independent of rotating download URLs.
        self._foreground += 1
        self._pending.pop(resource_id, None)
        try:
            if (file := self._on_demand_snapshot(resource_id)) is not None:
                return file
            task = self._prefetch_task
            if resource_id == self._prefetch_id and task is not None:
                # The server owns this prefetch. Cancelling one caller leaves other users intact.
                file = await asyncio.shield(task)
                if file is not None:
                    self._prefetch_hits += 1
                    self._retain(resource_id, file, speculative=False)
                    return DownloadedFile(
                        file.body, file.link.model_copy(), file.retrieved_at, file.digest
                    )
            async with self._download_lock:
                if (file := self._on_demand_snapshot(resource_id)) is not None:
                    return file
                self._prefetch_misses += int(self._queue_size > 0)
                return await self._fetch(resource_id, link, speculative=False)
        finally:
            self._foreground -= 1
            self._schedule_prefetch()

    def prefetch(self, links: Iterable[tuple[str, DownloadLink]]) -> None:
        """Queue source-derived candidates in rank order without waiting on the network."""
        if self._closed or not self._queue_size:
            return
        for resource_id, link in links:
            if len(self._pending) >= self._queue_size:
                break
            if resource_id == self._prefetch_id or resource_id in self._pending:
                continue
            regular = self.metadata.get(resource_id, touch=False)
            warmed = self._prefetch_metadata.get(resource_id, touch=False)
            if not self._cached_file(regular, touch=False) and not self._cached_file(
                warmed, touch=False
            ):
                self._pending[resource_id] = link.model_copy()
        self._schedule_prefetch()

    def _can_prefetch(self) -> bool:
        return bool(self._pending) and not (self._closed or self._foreground or self._prefetch_task)

    def _schedule_prefetch(self) -> None:
        if self._prefetch_timer is not None or not self._can_prefetch():
            return
        # Leave candidates queued during cooldown so a new foreground download can overtake.
        first_link = next(iter(self._pending.values()))
        self._prefetch_timer = asyncio.get_running_loop().call_later(
            self.portal.download_delay(first_link), self._start_prefetch, context=Context()
        )

    def _start_prefetch(self) -> None:
        self._prefetch_timer = None
        if not self._can_prefetch():
            return
        if self.portal.download_delay(next(iter(self._pending.values()))) > 0:
            self._schedule_prefetch()
            return
        resource_id, link = self._pending.popitem(last=False)
        self._prefetch_id = resource_id
        self._prefetch_task = asyncio.create_task(
            self._fetch_prefetch(resource_id, link), context=Context()
        )
        self._prefetch_task.add_done_callback(self._finish_prefetch, context=Context())

    async def _fetch_prefetch(self, resource_id: str, link: DownloadLink) -> DownloadedFile | None:
        async with self._download_lock:
            try:
                return await self._fetch(resource_id, link, speculative=True)
            except (SourceError, ValueError):
                # Speculative failures stay out of tool results and never create snapshots.
                return None

    def _finish_prefetch(self, task: asyncio.Task[DownloadedFile | None]) -> None:
        self._prefetch_task = None
        self._prefetch_id = None
        if not task.cancelled() and (error := task.exception()) is not None:
            LOG.error("file_prefetch_failed", exc_info=error)
        self._schedule_prefetch()

    def prefetch_diagnostics(self) -> dict[str, int]:
        return {
            "queue_limit": self._queue_size,
            "queued": len(self._pending),
            "in_flight": int(self._prefetch_task is not None),
            "hits": self._prefetch_hits,
            "misses": self._prefetch_misses,
        }

    def log_prefetch_diagnostics(self) -> None:
        if self._queue_size:
            LOG.info("file_prefetch %s", json.dumps(self.prefetch_diagnostics()))

    async def close(self) -> None:
        self._closed = True
        self.log_prefetch_diagnostics()
        self._pending.clear()
        if self._prefetch_timer is not None:
            self._prefetch_timer.cancel()
            self._prefetch_timer = None
        if self._prefetch_task is not None:
            self._prefetch_task.cancel()
            with CancelScope(shield=True), suppress(asyncio.CancelledError):
                await self._prefetch_task

    async def tables(
        self,
        resource_id: str,
        file: DownloadedFile,
        limit: int | None = None,
        *,
        scan_max_rows: int | None = None,
        scan_max_cells: int | None = None,
    ) -> list[ParsedTable]:
        """Parsed tables; `limit` bounds retained CSV rows while totals stay exact."""
        key = (
            f"tables:{resource_id}:{file.digest}:{file.link.format}:{limit}:"
            f"{scan_max_rows}:{scan_max_cells}"
        )
        async with self._parse_lock:
            cached = self.cache.get(key)
            if cached is not None:
                return await finish_worker(TABLES.validate_json, cached)
            tables = await finish_worker(
                parse_source,
                file.body,
                file.link.format or "",
                file.link.source_url,
                limit=limit,
                budgets=self.limits,
                scan_max_rows=scan_max_rows,
                scan_max_cells=scan_max_cells,
            )
            payload = await finish_worker(TABLES.dump_json, tables)
            self.cache.set(key, payload)
            return tables

    async def csv_table(self, resource_id: str, file: DownloadedFile) -> list[ParsedTable]:
        """The CSV table to profile: the complete one queries and charts read, if it fits.

        Sharing that snapshot means one parse and one cached copy per file instead of
        two. A CSV beyond the query budgets is profiled from its first rows as before.
        """
        try:
            return await self.tables(
                resource_id,
                file,
                scan_max_rows=self.scan.max_rows,
                scan_max_cells=self.scan.max_cells,
            )
        except SourceError as exc:
            if exc.code != "parse_limit_exceeded":
                raise
            return await self.tables(resource_id, file, self.inspect.max_rows)

    async def work(self, function, *args, **kwargs):
        """Query evaluation/serialization shares the parser's cancellation-safe slot."""
        async with self._parse_lock:
            return await finish_worker(function, *args, **kwargs)

    async def document(
        self, resource_id: str, file: DownloadedFile, page: int, *, tables: bool = False
    ) -> ParsedDocument:
        key = f"pdf:{resource_id}:{file.digest}:{page}:{tables}"
        async with self._parse_lock:
            cached = self.cache.get(key)
            if cached is not None:
                return await finish_worker(ParsedDocument.model_validate_json, cached)
            document = await finish_worker(
                parse_document_source,
                file.body,
                file.link.source_url,
                page=page,
                budgets=self.limits,
                tables=tables,
            )
            payload = await finish_worker(lambda: document.model_dump_json().encode())
            self.cache.set(key, payload)
            return document

    async def profile(
        self,
        resource_id: str,
        file: DownloadedFile,
        *,
        sheet: str | None,
        columns: list[str] | None,
        max_values: int,
    ) -> tuple[list[str], TableProfile]:
        """Sheet names and the selected table's profile for one retained snapshot."""
        key = "profile:" + json.dumps(
            [resource_id, file.digest, file.link.format, sheet, columns, max_values],
            ensure_ascii=False,
        )
        cached = self.cache.get(key) if self.cache_profiles else None
        if cached is not None:
            return PROFILE.validate_json(cached)
        csv = file.link.format == "csv"
        tables = await (
            self.csv_table(resource_id, file) if csv else self.tables(resource_id, file)
        )
        if not tables:
            raise SourceError(
                "parse_failed", "Workbook contains no worksheets", file.link.source_url
            )
        sheets = [] if csv else [table.sheet for table in tables]
        table = next((t for t in tables if t.sheet == sheet), None) if sheet else tables[0]
        if table is None:
            raise ValueError(f"Workbook has no sheet named {sheet!r}; sheets: {sheets}")
        async with self._parse_lock:
            profile = await finish_worker(
                profile_table, table, max_values=max_values, limits=self.inspect, columns=columns
            )
        result = (sheets, profile)
        if self.cache_profiles:
            self.cache.set(key, PROFILE.dump_json(result))
        return result
