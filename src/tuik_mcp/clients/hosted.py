"""Pause upstream traffic when an official host repeatedly fails."""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlsplit

import httpx

from tuik_mcp.clients.base import HttpClient, SourceError
from tuik_mcp.config import ALLOWED_HOSTS

FAILURE_LIMIT = 3
COOLDOWN_SECONDS = 30


@dataclass
class HostCircuit:
    failures: int = 0
    generation: int = 0
    retry_at: float | None = None
    probing: bool = False

    def admit(self) -> int | None:
        if self.retry_at is not None:
            if self.probing or monotonic() < self.retry_at:
                return None
            self.probing = True
        return self.generation

    def finish(self, generation: int, failed: bool | None) -> None:
        # A request started before the outage cannot close the circuit.
        if generation != self.generation:
            return
        self.probing = False
        if failed is None:
            return
        if not failed:
            self.failures = 0
            self.retry_at = None
            return
        self.failures += 1
        if self.failures >= FAILURE_LIMIT:
            self.retry_at = monotonic() + COOLDOWN_SECONDS
            self.generation += 1


class HostedHttpClient(HttpClient):
    """Share one circuit per allowed host across all pilot callers."""

    def __init__(self, settings, transport=None):
        super().__init__(settings, transport)
        self._circuits = {host: HostCircuit() for host in ALLOWED_HOSTS}
        self._download_pacing = asyncio.Lock()
        self._next_download = 0.0

    async def _pace_request(self, *, download: bool) -> None:
        if not download:
            await super()._pace_request(download=False)
            return

        async with self._download_pacing:
            await asyncio.sleep(max(0, self._next_download - monotonic()))
            await super()._pace_request(download=True)
            self._next_download = monotonic() + self.settings.download_interval_seconds

    @asynccontextmanager
    async def _stream(self, method: str, url: str, **kwargs):
        circuit = self._circuits[urlsplit(url).hostname]
        generation = circuit.admit()
        if generation is None:
            raise SourceError(
                "upstream_circuit_open",
                "TÜİK is temporarily unavailable for this source; retry later.",
                url,
            )
        failed = None
        try:
            async with super()._stream(method, url, **kwargs) as response:
                failed = response.status_code == 429 or response.status_code >= 500
                yield response
        except httpx.TransportError:
            failed = True
            raise
        except asyncio.CancelledError:
            failed = None
            raise
        finally:
            circuit.finish(generation, failed)
