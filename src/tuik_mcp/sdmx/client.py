"""Bearer tokens and bounded reads for the official TÜİK SDMX web service.

TÜİK issues a short-lived access token from its Keycloak realm in exchange for the
personal API key a user creates on Veri Portalı (Kullanıcı Bilgileri, SMS verified).
The key and the token are sent only to their two fixed hosts and never logged.
"""

import asyncio
import json
import time

import httpx

from tuik_mcp.clients.base import HttpClient, SourceError

BASE = "https://nsiws.tuik.gov.tr/rest"
TOKEN_URL = "https://giris.tuik.gov.tr/realms/web/protocol/openid-connect/token"
CLIENT_ID = "nsi-ws-consumer"
STRUCTURE = "application/vnd.sdmx.structure+json;version=1.0;urn=true"
CSV = "application/vnd.sdmx.data+csv;version=1.0.0"
TOKEN_BYTES = 64 * 1024
# Refresh this long before the token's own expiry so a request never carries a stale one.
REFRESH_MARGIN = 30.0
SETUP = (
    "Set TUIK_API_KEY to your personal TÜİK API key: sign in at "
    "https://veriportali.tuik.gov.tr, open Kullanıcı Bilgileri and create an API Anahtarı "
    "(SMS verification). The other tools work without a key."
)


class SdmxClient:
    def __init__(self, http: HttpClient):
        self.http = http
        secret = http.settings.api_key
        self._key = secret.get_secret_value().strip() if secret is not None else ""
        self._token: str | None = None
        self._expires = 0.0
        self._lock = asyncio.Lock()

    @property
    def configured(self) -> bool:
        return bool(self._key)

    def forget_token(self) -> None:
        self._token, self._expires = None, 0.0

    async def token(self) -> str:
        if not self.configured:
            raise SourceError("sdmx_not_configured", SETUP, BASE)
        async with self._lock:
            if self._token is not None and time.monotonic() < self._expires:
                return self._token
            await self.http._pace()
            try:
                async with self.http._stream(
                    "POST",
                    TOKEN_URL,
                    data={"grant_type": "password", "client_id": CLIENT_ID, "api_key": self._key},
                    headers={"Accept": "application/json", "Accept-Encoding": "identity"},
                ) as response:
                    body = b""
                    async for chunk in response.aiter_bytes():
                        body += chunk
                        if len(body) > TOKEN_BYTES:
                            raise SourceError(
                                "sdmx_token_failed", "Token response is too large", TOKEN_URL
                            )
                    status = response.status_code
            except httpx.TransportError as exc:
                raise SourceError(
                    "upstream_unavailable", "The TÜİK sign-in service did not answer", TOKEN_URL
                ) from exc
            # Keycloak answers a wrong or revoked key with 400/401 and, at TÜİK, also 500.
            if status in (400, 401, 403, 500):
                raise SourceError(
                    "sdmx_key_rejected",
                    f"TÜİK did not accept the API key (HTTP {status}). Check or renew "
                    "TUIK_API_KEY; if it is correct the sign-in service may be down.",
                    TOKEN_URL,
                )
            if status != 200:
                raise SourceError(
                    "upstream_http", f"TÜİK sign-in returned HTTP {status}", TOKEN_URL
                )
            try:
                payload = json.loads(body)
                token = payload["access_token"]
                lifetime = float(payload.get("expires_in", 300))
            except (ValueError, KeyError, TypeError) as exc:
                raise SourceError(
                    "malformed_response", "TÜİK sign-in returned no access token", TOKEN_URL
                ) from exc
            if not isinstance(token, str) or not token or any(ord(c) < 33 for c in token):
                raise SourceError(
                    "malformed_response", "TÜİK sign-in returned an invalid token", TOKEN_URL
                )
            self._token = token
            self._expires = time.monotonic() + max(0.0, lifetime - REFRESH_MARGIN)
            return token

    async def get(self, path: str, *, accept: str, params: dict | None = None) -> httpx.Response:
        url = BASE + path
        for attempt in range(2):
            token = await self.token()
            try:
                return await self.http.request(
                    "GET",
                    url,
                    params=params,
                    headers={"Authorization": f"Bearer {token}", "Accept": accept},
                    classify_status=True,
                    follow_redirects=False,
                )
            except SourceError as exc:
                # An expired or revoked token: take a fresh one once, then report.
                if exc.code in ("upstream_auth_required", "upstream_forbidden") and not attempt:
                    async with self._lock:
                        if self._token == token:
                            self.forget_token()
                    continue
                if exc.code == "upstream_not_found":
                    raise SourceError(
                        "upstream_not_found", "TÜİK SDMX has no such dataflow or data", url
                    ) from exc
                raise
        raise SourceError("sdmx_key_rejected", "TÜİK SDMX refused the access token", url)
