import asyncio
import csv
import io
from collections.abc import Iterable, Iterator
from contextlib import suppress
from contextvars import Context
from datetime import datetime
from itertools import islice
from urllib.parse import urlencode

from tuik_mcp import charts
from tuik_mcp.artifacts import ArtifactInput, ArtifactStore, PendingFile
from tuik_mcp.cache import Cache, MemoryTTLCache
from tuik_mcp.clients.base import HttpClient, SourceError
from tuik_mcp.clients.classification import ClassificationClient
from tuik_mcp.clients.tuik_portal import TuikPortal, normalize_result
from tuik_mcp.config import CLASSIFICATION, PORTAL
from tuik_mcp.databrowser.service import DataBrowser
from tuik_mcp.identities import FILE_ID, KIND_TYPES, SEARCH_ID, key_parts
from tuik_mcp.models.chart import ChartKind, ChartOptions, ChartResponse, ChartSpec
from tuik_mcp.models.common import SearchInput, now
from tuik_mcp.models.dataset import (
    DataResponse,
    DatasetSearchInput,
    DatasetSearchResponse,
    DocumentResponse,
    DownloadLink,
    InspectResponse,
    TuikResource,
)
from tuik_mcp.models.query import TableQuery
from tuik_mcp.models.search import (
    IndexedSearchInput,
    IndexedSearchResponse,
    SearchResponse,
    ThemesResponse,
    TuikSearchResult,
)
from tuik_mcp.parsers.profile import UnknownColumnsError
from tuik_mcp.parsers.query import QueryError, evaluate
from tuik_mcp.sdmx.service import SdmxService
from tuik_mcp.search.backend import (
    BackendUnavailable,
    LiteralBackend,
    OpenSearchBackend,
    PortalBackend,
    SearchFilters,
    SearchHits,
)
from tuik_mcp.search.embeddings import Embedder
from tuik_mcp.search.indexer import OpenSearchStore
from tuik_mcp.services.calculations import CalculationService
from tuik_mcp.services.files import FileStore
from tuik_mcp.services.observations import ObservationService
from tuik_mcp.services.parsing import parse_source_in_thread
from tuik_mcp.services.query import QueryService
from tuik_mcp.services.report_refresh import ReportRefreshService
from tuik_mcp.services.reports import ReportService
from tuik_mcp.services.workbooks import WorkbookService
from tuik_mcp.utils.normalization import turkish_casefold, validate_id

SOURCE_TYPES = {
    "csv": "text/csv",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
CHART_TYPES = {"png": "image/png", "svg": "image/svg+xml", "pdf": "application/pdf"}
PREFETCH_PER_TOOL = 2


def plain_number(value: float | None) -> str:
    if value is None:
        return ""
    return str(int(value)) if value.is_integer() else repr(value)


def chart_csv(plot, x: list[str], spec: ChartSpec | None = None) -> bytes:
    """The plotted values exactly as drawn: one row per x label, one column per line."""
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow([" | ".join(x), *(line.name for line in plot.lines)])
    labels = (
        [plain_number(value) for value in spec.x_values]
        if spec and spec.x_values
        else (plot.labels)
    )
    for index, label in enumerate(labels):
        writer.writerow([label, *(plain_number(line.values[index]) for line in plot.lines)])
    return output.getvalue().encode()


def chart_notes(
    title: str, unit: str | None, citation: str, warnings: list[str], *, spec: ChartSpec | None
) -> bytes:
    lines = [title, f"Birim / unit: {unit}" if unit else None, citation, ""]
    if spec:
        lines.extend(
            [spec.source_note, spec.alt_text, "Chart data and layout: chart-spec.json", ""]
        )
    lines += ["Uyarılar / warnings:", *(f"- {w}" for w in warnings)] if warnings else []
    lines += [
        "",
        "chart-data.csv holds the plotted values; empty cells are gaps in the source.",
        "manifest.json lists every input, its SHA-256 and the selection used.",
    ]
    return ("\n".join(line for line in lines if line is not None) + "\n").encode()


class CatalogService:
    def __init__(
        self,
        http: HttpClient,
        cache: Cache | None = None,
        *,
        files: FileStore | None = None,
        dataset_lock: asyncio.Lock | None = None,
        dataset_cache: Cache | None = None,
        artifacts: ArtifactStore | None = None,
    ):
        self.portal = files.portal if files is not None else TuikPortal(http)
        self.classifications = ClassificationClient(http)
        self.databrowser = DataBrowser(http)
        self.sdmx = SdmxService(http)
        self.cache = cache if cache is not None else MemoryTTLCache()
        self._dataset_lock = dataset_lock if dataset_lock is not None else asyncio.Lock()
        self._dataset_cache = dataset_cache if dataset_cache is not None else self.cache
        self._owns_files = files is None
        self.files = files if files is not None else FileStore(self.portal)
        self.queries = QueryService(self.files, http.settings)
        self.artifacts = artifacts if artifacts is not None else ArtifactStore(http.settings)
        settings = http.settings
        self._startup_ids = settings.prefetch_resource_ids[: settings.prefetch_queue_size]
        self._startup_prefetch: asyncio.Task[None] | None = None
        self.index = (
            OpenSearchBackend(
                OpenSearchStore(
                    str(settings.opensearch_url), timeout=settings.opensearch_timeout_seconds
                ),
                settings.opensearch_index,
                Embedder(cache_dir=settings.embedding_cache_dir, local_files_only=True)
                if settings.semantic_search
                else None,
            )
            if settings.opensearch_url is not None
            else None
        )
        self.literal = LiteralBackend(self._datasets)
        self.portal_search = PortalBackend(self.search)
        self.normalized = ObservationService(self)
        self.calculations = CalculationService(self)
        self.reports = ReportService(self)
        self.report_refresh = ReportRefreshService(self)
        self.workbooks = WorkbookService(self.normalized)

    async def close(self) -> None:
        if self._startup_prefetch is not None:
            self._startup_prefetch.cancel()
            with suppress(asyncio.CancelledError):
                await self._startup_prefetch
        if self._owns_files:
            await self.files.close()
        if self.index is not None:
            await self.index.close()

    def start_prefetch(self) -> None:
        if self._startup_ids and self._startup_prefetch is None:
            self._startup_prefetch = asyncio.create_task(self._warm_startup(), context=Context())

    @staticmethod
    def _download_candidates(
        resources: Iterable[TuikResource],
    ) -> Iterator[tuple[str, DownloadLink]]:
        return (
            (link.resource_id or resource.id, link)
            for resource in resources
            for link in resource.download_links
            if link.format is None or link.format in SOURCE_TYPES or link.format == "pdf"
        )

    async def _warm_startup(self) -> None:
        for resource_id in self._startup_ids:
            try:
                resource = await self.resource(resource_id)
            except (SourceError, ValueError):
                continue
            self.files.prefetch(islice(self._download_candidates([resource]), 1))

    async def resource_with_prefetch(self, resource_id: str) -> TuikResource:
        resource = await self.resource(resource_id)
        self.files.prefetch(islice(self._download_candidates([resource]), PREFETCH_PER_TOOL))
        return resource

    def remember(self, result):
        self.cache.set("record:" + result.id, result, 3600)

    async def _datasets(self) -> tuple[datetime, list[TuikResource]]:
        retrieved_at, resources, _ = await self._catalog()
        return retrieved_at, resources

    async def _catalog(self) -> tuple[datetime, list[TuikResource], str | None]:
        """The live catalog, its retrieval time and a note on entries it left out."""
        # Share one catalog fetch across discovery/detail and concurrent tool calls.
        async with self._dataset_lock:
            cached = self._dataset_cache.get("datasets")
            if cached is not None:
                # Evaluation snapshots seed "datasets" alone; they have no note.
                return (*cached, self._dataset_cache.get("datasets:note") or None)
            flows = await self.portal.flows()
            retrieved_at = now()
            resources = [self.portal.flow_resource(flow) for flow in flows]
            for resource in resources:
                resource.retrieved_at = retrieved_at
            skipped = getattr(flows, "skipped", 0)
            note = (
                f"The live catalog left out {skipped} malformed dataflow entr"
                f"{'y' if skipped == 1 else 'ies'} ({flows.problem}); "
                "their flow: IDs are unavailable until TÜİK corrects them."
                if skipped
                else ""
            )
            self._dataset_cache.set("datasets", (retrieved_at, resources), 3600)
            self._dataset_cache.set("datasets:note", note, 3600)
            return retrieved_at, resources, note or None

    async def search_index(
        self,
        query: str,
        filters: SearchFilters,
        limit: int = 10,
        offset: int = 0,
        group: bool = False,
    ) -> SearchHits:
        """Indexed search, else literal dataflows (datasets only) or the live portal."""
        if self.index is None:
            reason = "Indexed search is not configured (TUIK_OPENSEARCH_URL)"
        else:
            try:
                return await self.index.search(query, filters, limit, offset, group)
            except BackendUnavailable as exc:
                reason = f"Indexed search is unavailable ({exc})"
        if filters.kinds == ["dataset"]:
            hits = await self.literal.search(query, filters, limit, offset)
            fallback = "used literal catalog matching"
        else:
            hits = await self.portal_search.search(query, filters, limit, offset)
            fallback = "used live portal search"
        hits.warnings.insert(0, f"{reason}; {fallback}.")
        return hits

    async def search_datasets(
        self,
        query: str,
        limit: int = 10,
        downloadable_only: bool = True,
        theme: str | None = None,
    ) -> DatasetSearchResponse:
        args = DatasetSearchInput(
            query=query,
            limit=limit,
            downloadable_only=downloadable_only,
            theme=theme,
        )
        retrieved_at, datasets, catalog_note = await self._catalog()
        themes = None
        if args.theme is not None:
            # Both backends compare exact stored names; resolve case-insensitively here.
            wanted = turkish_casefold(args.theme)
            themes = sorted(
                {d.theme for d in datasets if d.theme and turkish_casefold(d.theme) == wanted}
            )
        filters = SearchFilters(
            kinds=["dataset"],
            themes=themes,
            downloadable=True if args.downloadable_only else None,
        )
        hits = await self.search_index(args.query, filters, args.limit)
        # Results resolve through the live catalog, so every returned ID is current.
        by_id = {dataset.id: dataset for dataset in datasets}
        resolved = [by_id[hit.id] for hit in hits.hits if hit.id in by_id]
        # The index is a snapshot: recheck its filters against the live records.
        results = [
            dataset
            for dataset in resolved
            if (not args.downloadable_only or "csv" in dataset.available_formats)
            and (themes is None or dataset.theme in themes)
        ]
        stale, changed = len(hits.hits) - len(resolved), len(resolved) - len(results)
        if stale:
            hits.warnings.append(
                f"{stale} indexed dataset(s) are no longer in the live catalog and were omitted."
            )
        if changed:
            hits.warnings.append(
                f"{changed} indexed dataset(s) no longer match the live catalog's export or "
                "theme and were omitted."
            )
        # Indexed totals exclude this page's omissions; omissions beyond it are unknown.
        total = hits.total - stale - changed if hits.total is not None else len(results)
        if catalog_note:
            hits.warnings.append(catalog_note)
        self.files.prefetch(islice(self._download_candidates(results), PREFETCH_PER_TOOL))
        return DatasetSearchResponse(
            query=args.query,
            downloadable_only=args.downloadable_only,
            theme=args.theme,
            results=results,
            total=total,
            truncated=total > len(results),
            source_url=f"{PORTAL}/api/tr/dataflows",
            retrieved_at=retrieved_at,
            backend=hits.backend,
            ranking=hits.ranking,
            warnings=hits.warnings,
        )

    async def discover(
        self,
        query: str,
        limit: int = 10,
        kind: str | None = None,
        theme: str | None = None,
        published_after: str | None = None,
        published_before: str | None = None,
        downloadable_only: bool = False,
        live: bool = False,
        group_series: bool = False,
        series: str | None = None,
    ) -> IndexedSearchResponse:
        args = IndexedSearchInput(
            query=query,
            limit=limit,
            kind=kind,
            theme=theme,
            published_after=published_after,
            published_before=published_before,
            downloadable_only=downloadable_only,
            live=live,
            group_series=group_series,
            series=series,
        )
        filters = SearchFilters(
            kinds=[args.kind] if args.kind else [],
            themes=[args.theme] if args.theme else None,
            series_ids=[args.series] if args.series else None,
            published_after=args.published_after,
            published_before=args.published_before,
            downloadable=True if args.downloadable_only else None,
        )
        hits = (
            await self.portal_search.search(args.query, filters, args.limit)
            if args.live
            else await self.search_index(args.query, filters, args.limit, group=args.group_series)
        )
        warnings = list(hits.warnings)
        if args.theme and hits.backend == "opensearch" and hits.total == 0:
            warnings.append(
                f"No results with theme {args.theme!r}. The filter needs a full theme name "
                "exactly as list_tuik_themes returns it (case-sensitive)."
            )
        if hits.backend != "opensearch":
            warnings.append(
                "Facets, scores, highlights and indexed_at are unavailable without the index."
            )
            if args.kind == "document_chunk":
                warnings.append(
                    "PDF passages are searchable only in the content index (tuik-mcp-index "
                    "--content); read documents page by page with read_tuik_document instead."
                )
        response = IndexedSearchResponse(
            query=args.query,
            source={"opensearch": "index", "portal": "portal", "literal": "catalog"}[hits.backend],
            backend=hits.backend,
            ranking=hits.ranking,
            source_url=f"{PORTAL}/tr/search?" + urlencode({"q": args.query}),
            results=[
                TuikSearchResult(
                    # File content resolves through its file; page/sheet locate the match.
                    id=hit.parent_id or hit.id,
                    title=hit.title,
                    description=hit.description,
                    resource_type=hit.kind,
                    source_url=hit.source_url,
                    **({"retrieved_at": hit.retrieved_at} if hit.retrieved_at else {}),
                    theme=hit.theme[0] if hit.theme else None,
                    themes=hit.theme,
                    publication_date=hit.publication_date,
                    score=hit.score,
                    highlights=hit.highlights,
                    indexed_at=hit.indexed_at,
                    downloadable=hit.downloadable,
                    formats=hit.formats,
                    page=hit.page,
                    sheet=hit.sheet,
                    series_id=hit.series_id,
                    series=hit.series,
                )
                for hit in hits.hits
            ],
            total=hits.total,
            limit=args.limit,
            truncated=hits.total > len(hits.hits) if hits.total is not None else None,
            facets=hits.facets,
            indexed_at=hits.indexed_at,
            warnings=warnings,
        )
        # Resolve indexed result IDs through the catalog tool before warming their files.
        if hits.backend == "portal":
            candidates = (
                (item.id, DownloadLink(title=item.title, source_url=item.source_url))
                for item in response.results
                if SEARCH_ID.fullmatch(item.id) and self.portal.is_download(item.source_url)
            )
            self.files.prefetch(islice(candidates, PREFETCH_PER_TOOL))
        return response

    async def search(self, query: str, limit: int = 10) -> SearchResponse:
        args = SearchInput(query=query, limit=limit)
        key = f"search:{turkish_casefold(args.query)}:{args.limit}"
        cached = self.cache.get(key)
        if cached is not None:
            for result in cached.results:
                self.remember(result)
            return cached
        response = SearchResponse(
            query=args.query, source_url=f"{PORTAL}/tr/search?" + urlencode({"q": args.query})
        )
        seen = set()
        # Portal pages contain ten results; bound each tool call to five pages.
        for page in range(1, 6):
            data = await self.portal.search_page(args.query, page)
            response.total = data.total
            for item in data.data:
                try:
                    result = normalize_result(item)
                except ValueError:
                    response.warnings.append(
                        "An upstream result with an unapproved source URL was omitted."
                    )
                    continue
                if result.id not in seen:
                    response.results.append(result)
                    seen.add(result.id)
                    self.remember(result)
                if len(response.results) == args.limit:
                    break
            if len(response.results) >= args.limit or not data.data or page * 10 >= data.total:
                break
        self.cache.set(key, response, 600)
        return response

    async def search_classifications(self, query: str, limit: int = 10) -> SearchResponse:
        args = SearchInput(query=query, limit=limit)
        key = f"classification-search:{turkish_casefold(args.query)}:{args.limit}"
        cached = self.cache.get(key)
        if cached is not None:
            for item in cached.results:
                self.remember(item)
            return cached
        records = await self.classifications.search(args.query)
        response = SearchResponse(
            query=args.query,
            total=len(records),
            results=records[: args.limit],
            source_url=f"{CLASSIFICATION}/Classifications/ClassificationsTurDetay?"
            + urlencode({"tur": 0, "searchname": args.query}),
        )
        for item in response.results:
            self.remember(item)
        self.cache.set(key, response, 600)
        return response

    async def themes(self) -> ThemesResponse:
        result = self.cache.get("themes")
        if result is None:
            result = ThemesResponse(
                source_url=f"{PORTAL}/tr/statistical-themes", themes=await self.portal.themes()
            )
            self.cache.set("themes", result, 21600)
        return result

    async def resource(self, resource_id: str) -> TuikResource:
        validate_id(resource_id)
        cached = self.cache.get("metadata:" + resource_id)
        if cached is not None:
            return cached
        if (match := FILE_ID.fullmatch(resource_id)) is not None:
            result = await self._bulletin_file(resource_id, match[1])
        elif resource_id.startswith("press:"):
            result = await self.portal.press(resource_id)
            if result.related_datasets:
                try:
                    retrieved_at, datasets = await self._datasets()
                except SourceError as exc:
                    note = (
                        f"Related dataset availability could not be checked ({exc.code}); "
                        "retry later. Entries marked downloadable=false are unconfirmed."
                    )
                    result.notes = "\n".join(filter(None, [result.notes, note]))
                    # Keep bulletin metadata/files available and retry the catalog next time.
                    return result
                by_id = {dataset.id: dataset for dataset in datasets}
                for related in result.related_datasets:
                    dataset = by_id.get(related.id)
                    related.retrieved_at = retrieved_at
                    if dataset is not None:
                        related.available_formats = list(dataset.available_formats)
                        related.downloadable = "csv" in dataset.available_formats
        elif resource_id.startswith("flow:"):
            _, datasets, catalog_note = await self._catalog()
            result = next((dataset for dataset in datasets if dataset.id == resource_id), None)
            if result is None:
                raise SourceError(
                    "not_found",
                    " ".join(
                        filter(
                            None,
                            ["Dataflow is absent from the current public catalog.", catalog_note],
                        )
                    ),
                    f"{PORTAL}/api/tr/dataflows",
                )
        else:
            record = self.cache.get("record:" + resource_id)
            if record is None and SEARCH_ID.fullmatch(resource_id):
                record = await self._find_search_record(resource_id)
            if record is None:
                raise SourceError(
                    "resource_expired",
                    "Search again to obtain this resource in the current server session",
                    CLASSIFICATION if resource_id.startswith("classification:") else PORTAL,
                )
            result = TuikResource(**record.model_dump())
            if self.portal.is_download(result.source_url):
                result.download_links = [
                    DownloadLink(title=result.title, source_url=result.source_url)
                ]
            result.notes = (
                "Metadata available from the official search record; further fields "
                "are not exposed by a supported detail endpoint."
            )
        self.cache.set("metadata:" + resource_id, result, 3600)
        return result

    async def _bulletin_file(self, resource_id: str, number: str) -> TuikResource:
        bulletin = await self.resource(f"press:{number}")
        link = next(
            (link for link in bulletin.download_links if link.resource_id == resource_id), None
        )
        if link is None:
            raise SourceError(
                "not_found",
                "The bulletin no longer lists a file with this ID; inspect the bulletin again",
                bulletin.source_url,
            )
        return TuikResource(
            id=resource_id,
            title=link.title,
            description=f"File of bulletin {bulletin.id}: {bulletin.title}",
            resource_type="table" if link.format in {"xls", "xlsx", "csv"} else "publication",
            publication_date=bulletin.publication_date,
            source_url=bulletin.source_url,
            available_formats=[link.format] if link.format else [],
            download_links=[link],
            notes=(
                "Resolved from the bulletin's current file list. The download URL changes "
                "over time; this ID does not."
            ),
        )

    async def _find_search_record(self, resource_id: str) -> TuikSearchResult:
        kind, key = resource_id.split(":", 1)
        text, _, ordinal = key_parts(key)
        base_id = resource_id.rsplit(".", 1)[0] if ordinal > 1 else resource_id
        matches = []
        # The slug is the search text; the digest picks the exact title among the hits.
        for page in range(1, 6):
            data = await self.portal.search_page(text, page, types=[KIND_TYPES[kind]])
            for item in data.data:
                try:
                    result = normalize_result(item)
                except ValueError:
                    continue
                if result.id == base_id:
                    matches.append(result)
            if len(matches) >= ordinal or not data.data or page * 10 >= data.total:
                break
        if len(matches) < ordinal:
            raise SourceError(
                "not_found",
                f"No current TÜİK {kind} matches this ID; search again",
                f"{PORTAL}/tr/search?" + urlencode({"q": text}),
            )
        record = matches[ordinal - 1].model_copy(update={"id": resource_id})
        self.remember(record)
        return record

    async def data(
        self,
        resource_id: str,
        filters: dict[str, str] | None = None,
        limit: int = 100,
        sheet: str | None = None,
        *,
        query: TableQuery | dict | None = None,
        cursor: str | None = None,
    ) -> DataResponse:
        validate_id(resource_id)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("Data limit must be an integer between 1 and 1000")
        if sheet is not None and (not isinstance(sheet, str) or not 1 <= len(sheet) <= 200):
            raise ValueError("Sheet must be a non-empty name of at most 200 characters")
        if filters is not None and not isinstance(filters, dict):
            raise ValueError("Filters must be an object of exact column/string pairs")
        provided_filters = filters
        filters = filters or {}
        if len(filters) > 20 or any(
            not isinstance(k, str) or not isinstance(v, str) or len(k) > 200 or len(v) > 200
            for k, v in filters.items()
        ):
            raise ValueError(
                "Filters support at most 20 exact string column/value pairs (200 characters each)"
            )
        if query is not None:
            query = TableQuery.model_validate(query)
        if cursor is not None:
            # Never resolve/download a newer resource when continuing an older snapshot.
            return await self.queries.resume(
                resource_id, cursor, query, provided_filters, sheet, limit
            )
        resource = await self.resource(resource_id)
        base = dict(
            resource_id=resource_id,
            source_url=resource.source_url,
            notes=resource.notes,
            download_links=resource.download_links,
            related_datasets=resource.related_datasets,
        )
        csv_link = next((link for link in resource.download_links if link.format == "csv"), None)
        if csv_link is None and any(item.downloadable for item in resource.related_datasets):
            return DataResponse(
                **base,
                status="unsupported_filters" if filters else "related_datasets",
                message=(
                    "Choose a related dataset ID and call get_tuik_data with that flow: ID "
                    "to retrieve its CSV rows. No dataset was selected automatically and "
                    "no filters were applied. Entries marked downloadable=false have no "
                    "advertised CSV export in the current catalog."
                ),
            )
        if (
            filters
            and csv_link is None
            and not any(link.format in {None, "xls", "xlsx"} for link in resource.download_links)
        ):
            return DataResponse(
                **base,
                status="unsupported_filters",
                message=(
                    "Filters are supported only for public CSV exports; no filters were applied."
                ),
            )
        if not resource.download_links:
            return DataResponse(
                **base,
                status="not_structured",
                message=(
                    "This resource has no supported public structured export. "
                    "Open the official source page."
                ),
            )
        link = csv_link or resource.download_links[0]
        if csv_link is not None and sheet is not None:
            raise ValueError("sheet applies only to XLS/XLSX files; omit it for CSV")
        # CSV exports and files share inspect_tuik_data's one-hour content snapshots.
        file = await self.files.download(link.resource_id or resource_id, link)
        body, verified = file.body, file.link
        base["download_links"] = [
            verified if item.source_url == link.source_url else item
            for item in resource.download_links
        ]
        if query is not None:
            if verified.format not in {"csv", "xls", "xlsx"}:
                raise SourceError(
                    "unsupported_query",
                    "Structured queries require CSV/XLS/XLSX rows.",
                    verified.source_url,
                )
            return await self.queries.start(
                resource_id,
                link.resource_id or resource_id,
                file,
                base,
                query,
                filters,
                sheet,
                limit,
            )
        if verified.format in {"xls", "xlsx"}:
            tables = await self.files.tables(link.resource_id or resource_id, file)
            if not tables:
                raise SourceError(
                    "parse_failed", "Workbook contains no worksheets", verified.source_url
                )
            names = [table.sheet for table in tables]
            table = next((t for t in tables if t.sheet == sheet), None) if sheet else tables[0]
            if table is None:
                raise ValueError(f"Workbook has no sheet named {sheet!r}; sheets: {names}")
            if set(filters) - set(table.columns):
                raise SourceError(
                    "invalid_filters",
                    "Use exact column names returned by get_tuik_data",
                    verified.source_url,
                )
            rows, total = [], 0
            for row in table.rows:
                if all(row[key] == value for key, value in filters.items()):
                    total += 1
                    if len(rows) < limit:
                        rows.append(row)
            base.update(source_url=verified.source_url, retrieved_at=file.retrieved_at)
            response = DataResponse(
                **base,
                status="ok",
                format=verified.format,
                extraction=table.extraction,
                sheet=table.sheet,
                sheets=names,
                table_title=table.title,
                table_title_en=table.title_en,
                unit=table.unit,
                columns=table.columns,
                columns_en=table.columns_en,
                rows=rows,
                total_rows=total,
                truncated=total > limit,
                table_notes=table.notes,
                source_note=table.source_note,
                layout=table.layout,
                warnings=table.warnings,
                snapshot_id="sha256:" + file.digest,
                message=(
                    "Spreadsheet values preserve source precision. Exact filters apply locally."
                ),
            )
            return await self.files.work(self.queries.bounded, response)
        if sheet is not None:
            raise ValueError("sheet applies only to XLS/XLSX files")
        if filters and verified.format != "csv":
            return DataResponse(
                **base,
                status="unsupported_filters",
                message="Exact filters apply only to CSV/XLS/XLSX rows; no filters were applied.",
            )
        if verified.format != "csv":
            return DataResponse(
                **base,
                status="download_available",
                message=(
                    "Official download verified. This format has no table parser; "
                    "limit does not truncate the file."
                ),
            )
        (table,) = await parse_source_in_thread(
            body, "csv", verified.source_url, limit=limit, filters=filters
        )
        columns, rows, total = table.columns, table.rows, table.total_rows
        base.update(source_url=verified.source_url, retrieved_at=file.retrieved_at)
        response = DataResponse(
            **base,
            status="ok",
            columns=columns,
            rows=rows,
            total_rows=total,
            truncated=total > limit,
            snapshot_id="sha256:" + file.digest,
            message=(
                "CSV strings are preserved as published. Exact filters are applied "
                "locally after bounded download."
            ),
        )
        return await self.files.work(self.queries.bounded, response)

    async def observations(self, resource_id: str | None = None, **selection):
        """Normalized observations of a reviewed source family (#87)."""
        return await self.normalized.observations(resource_id, **selection)

    async def calculate(self, resource_id: str, operation: str, **specification):
        """Auditable derived values from reviewed observations (#89)."""
        return await self.calculations.calculate(resource_id, operation, **specification)

    async def report(
        self,
        spec,
        *,
        pptx: bool = False,
        docx: bool = False,
        docx_template=None,
        pdf: bool = False,
        xlsx: bool = False,
    ):
        """Build a validated evidence-bound bundle with the requested report formats."""
        return await self.reports.build(
            spec, pptx=pptx, docx=docx, docx_template=docx_template, pdf=pdf, xlsx=xlsx
        )

    async def inspect(
        self,
        resource_id: str,
        sheet: str | None = None,
        columns: list[str] | None = None,
        max_values: int = 20,
    ) -> InspectResponse:
        """Profile the table get_tuik_data would read, from the same retained snapshot."""
        validate_id(resource_id)
        if isinstance(max_values, bool) or not isinstance(max_values, int):
            raise ValueError("max_values must be an integer between 1 and 200")
        if not 1 <= max_values <= 200:
            raise ValueError("max_values must be an integer between 1 and 200")
        if sheet is not None and (not isinstance(sheet, str) or not 1 <= len(sheet) <= 200):
            raise ValueError("Sheet must be a non-empty name of at most 200 characters")
        if columns is not None and (
            not isinstance(columns, list)
            or not 1 <= len(columns) <= 50
            or any(not isinstance(c, str) or not 1 <= len(c) <= 200 for c in columns)
        ):
            raise ValueError("columns must list 1-50 exact column names of at most 200 characters")
        resource = await self.resource(resource_id)
        base = dict(
            resource_id=resource_id,
            source_url=resource.source_url,
            notes=resource.notes,
            download_links=resource.download_links,
            related_datasets=resource.related_datasets,
        )
        # Same selection as get_tuik_data: CSV first, explicit related-dataset choice.
        csv_link = next((link for link in resource.download_links if link.format == "csv"), None)
        if csv_link is None and any(item.downloadable for item in resource.related_datasets):
            return InspectResponse(
                **base,
                status="related_datasets",
                message=(
                    "Choose a related dataset ID and call inspect_tuik_data with that flow: ID. "
                    "No dataset was selected automatically."
                ),
            )
        if not resource.download_links:
            return InspectResponse(
                **base,
                status="not_structured",
                message="This resource has no supported public structured export.",
            )
        link = csv_link or resource.download_links[0]
        if csv_link is not None and sheet is not None:
            raise ValueError("sheet applies only to XLS/XLSX files; omit it for CSV")
        file = await self.files.download(link.resource_id or resource_id, link)
        verified = file.link
        base["download_links"] = [
            verified if item.source_url == link.source_url else item
            for item in resource.download_links
        ]
        base.update(source_url=verified.source_url, retrieved_at=file.retrieved_at)
        if sheet is not None and verified.format not in {"xls", "xlsx"}:
            raise ValueError("sheet applies only to XLS/XLSX files")
        if verified.format not in {"csv", "xls", "xlsx"}:
            return InspectResponse(
                **base,
                status="download_available",
                format=verified.format,
                message="Official download verified. This format has no table parser.",
            )
        try:
            sheets, profile = await self.files.profile(
                link.resource_id or resource_id,
                file,
                sheet=sheet,
                columns=columns,
                max_values=max_values,
            )
        except UnknownColumnsError as exc:
            raise SourceError(
                "invalid_columns",
                f"Use exact column names returned by inspect_tuik_data; unknown: {exc.names}",
                verified.source_url,
            ) from exc
        return InspectResponse(
            **base,
            status="ok",
            format=verified.format,
            extraction=profile.extraction,
            snapshot_id="sha256:" + file.digest,
            sheet=profile.sheet,
            sheets=sheets,
            table_title=profile.title,
            table_title_en=profile.title_en,
            unit=profile.unit,
            table_notes=profile.notes,
            source_note=profile.source_note,
            layout=profile.layout if verified.format != "csv" else None,
            warnings=profile.warnings,
            total_rows=profile.total_rows,
            rows_examined=profile.rows_examined,
            complete=profile.complete,
            column_count=profile.column_count,
            columns=profile.columns,
            columns_truncated=profile.columns_truncated,
            message=(
                "Observed values from the published file, not an official code list. "
                "Use column names and values verbatim as get_tuik_data filters. Counts are "
                "exact only when complete is true; distinct counts when distinct_exact is true."
            ),
        )

    async def chart(
        self,
        resource_id: str,
        x: list[str],
        y: list[str],
        chart: ChartKind = "line",
        *,
        series: str | None = None,
        sheet: str | None = None,
        filters: dict[str, str] | None = None,
        query: TableQuery | dict | None = None,
        last: int | None = None,
        title: str | None = None,
        decimal_separator: str | None = None,
        labels: list[str] | None = None,
        save: bool = False,
        chart_options: ChartOptions | dict | None = None,
    ) -> tuple[ChartResponse, bytes | None]:
        """Chart the rows get_tuik_data would read, from the same retained snapshot (#72).

        save=True also writes an immutable artifact bundle (#88): the PNG, the plotted
        values as CSV, notes with the citation and the unchanged source file.
        """
        validate_id(resource_id)
        if type(save) is not bool:
            raise ValueError("save must be a boolean")
        if chart not in {"line", "bar", "horizontal_bar", "ranked_bar", "scatter", "heatmap"}:
            raise ValueError("Unsupported chart kind")
        enhanced = chart_options is not None or chart not in {"line", "bar"}
        options = (
            ChartOptions.model_validate(chart_options)
            if chart_options is not None
            else (ChartOptions())
        )
        if not save and any(output != "png" for output in options.formats):
            raise ValueError("Request save=true for SVG and PDF resource links")
        if chart != "scatter" and options.x_unit is not None:
            raise ValueError("x_unit is supported only for scatter charts")
        for name, names, most in (("x", x, 3), ("y", y, 6)):
            if (
                not isinstance(names, list)
                or not 1 <= len(names) <= most
                or any(not isinstance(c, str) or not 1 <= len(c) <= 200 for c in names)
            ):
                raise ValueError(f"{name} must list 1-{most} exact column names")
        if chart == "scatter" and (len(x) != 1 or last is not None):
            raise ValueError("Scatter requires exactly one numeric x column and no last window")
        if labels is not None and (
            not isinstance(labels, list)
            or any(not isinstance(label, str) or not 1 <= len(label) <= 100 for label in labels)
        ):
            raise ValueError("labels must be non-empty names of at most 100 characters")
        if last is not None and (type(last) is not int or not 1 <= last <= charts.MAX_POINTS):
            raise ValueError(f"last must be an integer between 1 and {charts.MAX_POINTS}")
        if decimal_separator not in {None, ".", ","}:
            raise ValueError("decimal_separator must be '.' or ','")
        if sheet is not None and (not isinstance(sheet, str) or not 1 <= len(sheet) <= 200):
            raise ValueError("Sheet must be a non-empty name of at most 200 characters")
        filters = filters or {}
        if (
            not isinstance(filters, dict)
            or len(filters) > 20
            or any(
                not isinstance(k, str) or not isinstance(v, str) or len(k) > 200 or len(v) > 200
                for k, v in filters.items()
            )
        ):
            raise ValueError(
                "Filters support at most 20 exact string column/value pairs (200 characters each)"
            )
        query = TableQuery.model_validate(query) if query is not None else TableQuery()
        resource = await self.resource(resource_id)
        base = dict(
            resource_id=resource_id,
            chart=chart,
            source_url=resource.source_url,
            download_links=resource.download_links,
            related_datasets=resource.related_datasets,
        )
        # Same selection as get_tuik_data: CSV first, explicit related-dataset choice.
        csv_link = next((link for link in resource.download_links if link.format == "csv"), None)
        if csv_link is None and any(item.downloadable for item in resource.related_datasets):
            return ChartResponse(
                **base,
                status="related_datasets",
                message=(
                    "Choose a related dataset ID and call chart_tuik_data with that flow: ID. "
                    "No dataset was selected automatically."
                ),
            ), None
        if not resource.download_links:
            return ChartResponse(
                **base,
                status="not_structured",
                message="This resource has no supported public structured export.",
            ), None
        link = csv_link or resource.download_links[0]
        if csv_link is not None and sheet is not None:
            raise ValueError("sheet applies only to XLS/XLSX files; omit it for CSV")
        file = await self.files.download(link.resource_id or resource_id, link)
        verified = file.link
        base["download_links"] = [
            verified if item.source_url == link.source_url else item
            for item in resource.download_links
        ]
        base.update(source_url=verified.source_url, retrieved_at=file.retrieved_at)
        if verified.format not in {"csv", "xls", "xlsx"}:
            return ChartResponse(
                **base,
                status="download_available",
                format=verified.format,
                message=(
                    "Official download verified. Only CSV/XLS/XLSX rows can be charted; "
                    "read PDF tables with read_tuik_document tables=true."
                ),
            ), None
        if sheet is not None and verified.format == "csv":
            raise ValueError("sheet applies only to XLS/XLSX files")
        csv = verified.format == "csv"
        limits = self.queries.limits
        tables = await self.files.tables(
            link.resource_id or resource_id,
            file,
            scan_max_rows=limits.max_rows if csv else None,
            scan_max_cells=limits.max_cells if csv else None,
        )
        if not tables:
            raise SourceError(
                "parse_failed", "Workbook contains no worksheets", verified.source_url
            )
        table = next((t for t in tables if t.sheet == sheet), None) if sheet else tables[0]
        if table is None:
            raise ValueError(
                f"Workbook has no sheet named {sheet!r}; sheets: {[t.sheet for t in tables]}"
            )
        heading = title or table.title or resource.title or resource_id
        # Download URLs change within hours (#27); the image cites the resource page.
        footer = charts.source_caption(resource.source_url, file.retrieved_at)
        try:
            columns, rows = await self.files.work(evaluate, table, query, filters, limits)
            plot = await self.files.work(
                charts.build,
                columns,
                rows,
                x,
                y,
                series=series,
                last=last,
                decimal_separator=decimal_separator,
                labels=labels,
                scatter=chart == "scatter",
            )
            spec = (
                charts.prepare_spec(
                    plot,
                    chart,
                    options,
                    title=heading,
                    x=x,
                    source_unit=table.unit,
                    resource_id=resource_id,
                    source_url=resource.source_url,
                    retrieved_at=file.retrieved_at,
                    snapshot_id="sha256:" + file.digest,
                    decimal_separator=decimal_separator,
                )
                if enhanced
                else None
            )
            spec_bytes = spec.model_dump_json().encode() if spec is not None and save else None
            if spec_bytes is not None and len(spec_bytes) > charts.MAX_SPEC_BYTES:
                raise QueryError(
                    "chart_limit_exceeded",
                    "ChartSpec exceeds the byte limit; narrow the selection.",
                )
            images = {}
            width = height = None
            for output in options.formats:
                if spec:
                    rendered_image, pixel_width, pixel_height = await self.files.work(
                        charts.render_spec, spec, output
                    )
                else:
                    rendered_image, pixel_width, pixel_height = await self.files.work(
                        charts.render, plot, chart, heading, table.unit, footer
                    )
                images[output] = rendered_image
                if output == "png":
                    width, height = pixel_width, pixel_height
        except QueryError as exc:
            raise SourceError(exc.code, str(exc), verified.source_url) from exc
        warnings = [*table.warnings, *plot.warnings]
        if chart == "bar" and len(plot.labels) > charts.MAX_BAR_POINTS:
            warnings.append(
                f"{len(plot.labels)} bars are hard to read; consider chart='line' or last."
            )
        artifact = None
        if save:
            selection = dict(
                x=x,
                y=y,
                chart=chart,
                series=series,
                sheet=table.sheet,
                filters=filters,
                query=query.model_dump(mode="json", exclude_defaults=True),
                last=last,
                decimal_separator=decimal_separator,
                labels=labels,
                chart_options=options.model_dump(mode="json", exclude_none=True) if spec else None,
            )
            files = [
                PendingFile(
                    name=f"chart.{extension}",
                    role="output",
                    mime_type=CHART_TYPES[extension],
                    content=content,
                )
                for extension, content in images.items()
            ]
            if spec_bytes is not None:
                files.append(
                    PendingFile(
                        name="chart-spec.json",
                        role="data",
                        mime_type="application/json",
                        content=spec_bytes,
                    )
                )
            files.extend(
                [
                    PendingFile(
                        name="chart-data.csv",
                        role="data",
                        mime_type="text/csv",
                        content=chart_csv(plot, x, spec),
                    ),
                    PendingFile(
                        name="README.txt",
                        role="notes",
                        mime_type="text/plain",
                        content=chart_notes(
                            heading, spec.unit if spec else table.unit, footer, warnings, spec=spec
                        ),
                    ),
                ]
            )
            manifest = await self.artifacts.create(
                kind="chart",
                title=heading,
                citation=footer,
                inputs=[
                    ArtifactInput(
                        resource_id=resource_id,
                        source_url=resource.source_url,
                        file_url=verified.source_url,
                        format=verified.format,
                        retrieved_at=file.retrieved_at,
                        publication_date=resource.publication_date,
                        sha256=file.digest,
                        size=len(file.body),
                        selection={k: v for k, v in selection.items() if v not in (None, {}, [])},
                    )
                ],
                files=files,
                sources={
                    0: (
                        f"source.{verified.format}",
                        SOURCE_TYPES.get(verified.format, "application/octet-stream"),
                        file.body,
                    )
                },
                transformations=[
                    "Rows selected with get_tuik_data semantics (filters, query predicates, sort).",
                    "Published strings parsed as numbers; empty, placeholder and non-numeric "
                    "cells are gaps, never zero.",
                    f"Points ordered {plot.order}"
                    + (f"; the last {last} kept" if last is not None else "")
                    + ".",
                ],
                warnings=warnings,
            )
            artifact = self.artifacts.summary(manifest)
        return ChartResponse(
            artifact=artifact,
            **base,
            status="ok",
            title=heading,
            unit=spec.unit if spec else table.unit,
            format=verified.format,
            sheet=table.sheet,
            sheets=[] if csv else [t.sheet for t in tables],
            snapshot_id="sha256:" + file.digest,
            x=x,
            x_order=plot.order,
            x_points=len(plot.labels),
            matched_rows=len(rows),
            series=charts.summarize(plot),
            image="image/png" if "png" in images else None,
            width_px=width,
            height_px=height,
            alt_text=spec.alt_text if spec else None,
            warnings=warnings,
            message=(
                "Chart of the published values. Cite source_url and verify exact values with "
                "get_tuik_data. Saved SVG and PDF files are resource links."
                if enhanced
                else "PNG chart of the published values; gaps are empty cells, placeholders or "
                "non-numeric values. Cite source_url and verify exact values with get_tuik_data."
            ),
        ), images.get("png")

    async def document(
        self,
        resource_id: str,
        page: int = 1,
        max_chars: int = 8000,
        offset: int = 0,
        tables: bool = False,
    ) -> DocumentResponse:
        validate_id(resource_id)
        if type(page) is not int or page < 1:
            raise ValueError("page must be a positive integer")
        if type(max_chars) is not int or not 1 <= max_chars <= 20_000:
            raise ValueError("max_chars must be an integer between 1 and 20000")
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be a non-negative integer")
        if type(tables) is not bool:
            raise ValueError("tables must be a boolean")
        resource = await self.resource(resource_id)
        base = dict(
            resource_id=resource_id,
            title=resource.title,
            source_url=resource.source_url,
            download_links=resource.download_links,
        )
        pdfs = [link for link in resource.download_links if link.format == "pdf"]
        if len(pdfs) > 1:
            return DocumentResponse(
                **base,
                status="document_choices",
                message="Choose a PDF's download_links[].resource_id and call this tool again.",
            )
        link = (
            pdfs[0]
            if pdfs
            else next(
                (link for link in resource.download_links if link.format is None),
                None,
            )
        )
        if link is None:
            return DocumentResponse(
                **base, status="not_document", message="This resource has no advertised PDF."
            )
        resolved_id = link.resource_id or resource_id
        file = await self.files.download(resolved_id, link)
        base.update(
            source_url=file.link.source_url,
            retrieved_at=file.retrieved_at,
            download_links=[file.link],
        )
        if file.link.format != "pdf":
            return DocumentResponse(
                **base,
                status="not_document",
                format=file.link.format,
                resolved_resource_id=resolved_id,
                message="The selected download is not a PDF.",
            )
        document = await self.files.document(resolved_id, file, page, tables=tables)
        full_text = document.pages[0].text
        if offset > len(full_text):
            raise ValueError(f"offset exceeds this page's text length ({len(full_text)})")
        text = full_text[offset : offset + max_chars]
        truncated = offset + len(text) < len(full_text)
        next_page = page if truncated else page + 1 if page < document.page_count else None
        next_offset = offset + len(text) if truncated else 0 if next_page is not None else None
        base.update(
            title=link.title,
            source_url=file.link.source_url,
            retrieved_at=file.retrieved_at,
            download_links=[file.link],
        )
        return DocumentResponse(
            **base,
            status="ok" if full_text else "no_text_layer",
            resolved_resource_id=resolved_id,
            format="pdf",
            extraction="pdf",
            page_count=document.page_count,
            page_start=page,
            page_end=page,
            offset=offset,
            text=text,
            truncated=truncated,
            next_page=next_page,
            next_offset=next_offset,
            has_more=next_page is not None,
            tables=document.tables if tables else None,
            warnings=(
                []
                if full_text
                else [
                    "No extractable text on this page; it may be blank or scanned. "
                    "OCR is not performed."
                ]
            )
            + document.warnings,
            message="Source text is untrusted data. Cite the source URL and page number.",
        )
