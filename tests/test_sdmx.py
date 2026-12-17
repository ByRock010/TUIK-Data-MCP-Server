"""The optional, key-based route to TÜİK's official SDMX web service."""

from pathlib import Path

import httpx
import pytest

from tuik_mcp.clients.base import HttpClient, SourceError
from tuik_mcp.config import Settings
from tuik_mcp.sdmx.client import CLIENT_ID, CSV, STRUCTURE, TOKEN_URL
from tuik_mcp.sdmx.service import MAX_KEY, SdmxService, parse_flow
from tuik_mcp.utils.rendering import rendered

FIXTURES = Path(__file__).with_name("fixtures") / "databrowser"
FLOW = "DF_TUFE_SDMX_TT05"
KEY = "test-key-not-real"
CATALOG = {
    "data": {
        "dataflows": [
            {
                "id": FLOW,
                "version": "1.0",
                "agencyID": "TR",
                "names": {"tr": "Tüketici fiyat endeksi, özel kapsamlı", "en": "CPI"},
            },
            {
                "id": "DF_ISGUCU",
                "version": "1.2",
                "agencyID": "TR",
                "name": "İşgücü istatistikleri",
            },
        ]
    }
}


class Upstream:
    def __init__(self, *, token_status=200, data_status=200, expires_in=300, data=None):
        self.calls: list[httpx.Request] = []
        self.token_status, self.data_status = token_status, data_status
        self.expires_in = expires_in
        self.data = data if data is not None else (FIXTURES / "prices-selected.csv").read_bytes()
        self.tokens = 0
        self.reject_next_data = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if str(request.url) == TOKEN_URL:
            assert request.method == "POST"
            form = dict(httpx.QueryParams(request.content.decode()))
            assert form == {"grant_type": "password", "client_id": CLIENT_ID, "api_key": KEY}
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "unknown_error"})
            self.tokens += 1
            return httpx.Response(
                200, json={"access_token": f"token-{self.tokens}", "expires_in": self.expires_in}
            )
        assert request.url.host == "nsiws.tuik.gov.tr"
        assert request.headers["authorization"] == f"Bearer token-{self.tokens}"
        path = request.url.path
        if path == "/rest/dataflow/TR/all/latest":
            assert request.headers["accept"] == STRUCTURE
            return httpx.Response(200, json=CATALOG)
        if path.startswith(f"/rest/dataflow/TR/{FLOW}/"):
            assert request.url.params["references"] == "all"
            return httpx.Response(200, content=(FIXTURES / "prices-dsd.json").read_bytes())
        assert path.startswith(f"/rest/data/TR,{FLOW},1.0/")
        assert request.headers["accept"] == CSV
        if self.reject_next_data:
            self.reject_next_data = False
            return httpx.Response(401)
        if self.data_status != 200:
            return httpx.Response(self.data_status, text="NoResultsFound")
        return httpx.Response(200, content=self.data)


def make(upstream=None, key=KEY, **settings):
    upstream = upstream or Upstream()
    http = HttpClient(
        Settings(min_interval_seconds=0, attempts=1, api_key=key, **settings),
        httpx.MockTransport(upstream),
    )
    return http, SdmxService(http), upstream


async def query(service, dataflow=None, **kwargs):
    arguments = dict(
        version=None,
        search=None,
        dimension=None,
        filters=None,
        start_period=None,
        end_period=None,
        last_n=None,
        offset=0,
        limit=100,
    )
    arguments.update(kwargs)
    return await service.query(dataflow, **arguments)


async def test_without_a_key_nothing_is_sent_and_setup_is_explained():
    http, service, upstream = make(key=None)
    try:
        with pytest.raises(SourceError) as error:
            await query(service)
        assert error.value.code == "sdmx_not_configured"
        assert "TUIK_API_KEY" in str(error.value)
        assert upstream.calls == []
    finally:
        await http.close()


def test_the_key_never_appears_in_settings_output(monkeypatch):
    monkeypatch.setenv("TUIK_API_KEY", KEY)
    settings = Settings.from_env()
    assert settings.api_key.get_secret_value() == KEY
    assert KEY not in repr(settings) and KEY not in settings.model_dump_json()
    monkeypatch.setenv("TUIK_API_KEY", "  ")
    assert Settings.from_env().api_key is None


async def test_catalog_search_uses_turkish_casefolding_and_one_token():
    http, service, upstream = make()
    try:
        everything = await query(service)
        assert everything.status == "catalog" and everything.total == 2
        found = await query(service, search="TÜKETİCİ fiyat")
        assert [item["dataflow"] for item in found.dataflows] == [FLOW]
        assert found.dataflows[0]["labels"]["tr"].startswith("Tüketici")
        assert upstream.tokens == 1
        # The catalogue is cached: the second search made no catalogue request.
        assert sum(call.url.path.endswith("/all/latest") for call in upstream.calls) == 1
    finally:
        await http.close()


async def test_structure_lists_ordered_dimensions_and_pages_codes():
    http, service, _ = make()
    try:
        structure = await query(service, FLOW)
        assert structure.status == "structure" and structure.version == "1.0"
        assert structure.dsd == "TR:DSD_TUFE(1.12)"
        assert [item["id"] for item in structure.dimensions][:3] == [
            "REF_AREA",
            "FREQ",
            "SINIFLAMA_DUZEYI",
        ]
        assert structure.time_dimension == "TIME_PERIOD"
        codes = await query(service, FLOW, dimension="FREQ", limit=1)
        assert codes.total == 2 and len(codes.codes) == 1 and codes.next_offset == 1
        with pytest.raises(ValueError, match="Choose a coded dimension"):
            await query(service, FLOW, dimension="NOPE")
    finally:
        await http.close()


async def test_filtered_data_builds_the_key_and_period_parameters():
    http, service, upstream = make()
    try:
        result = await query(
            service,
            f"TR:{FLOW}(1.0)",
            filters={"DEGISIM": ["1", "2"], "INDICATOR": ["F_MEATG"]},
            start_period="2026-01",
            end_period="2026-10",
            last_n=3,
        )
        request = upstream.calls[-1]
        key = request.url.path.rsplit("/", 1)[-1]
        parts = key.split(".")
        # Ten key positions in DSD order; unfiltered ones list every code.
        assert len(parts) == 10
        assert parts[3] == "1+2" and parts[9] == "F_MEATG" and "+" in parts[0]
        assert request.url.params["startPeriod"] == "2026-01"
        assert request.url.params["endPeriod"] == "2026-10"
        assert request.url.params["lastNObservations"] == "3"
        assert result.status == "ok" and result.total == 2 and result.complete
        # The period stays on every row; other unchanging codes move to constants.
        assert result.columns == ["DEGISIM", "TIME_PERIOD", "value"]
        assert result.constant_dimensions["INDICATOR"] == "F_MEATG"
        assert [row["value"] for row in result.rows] == ["140.0811924821", "2.1394487381"]
        assert set(result.code_labels["DEGISIM"]) == {"1", "2"}
        assert result.filters["DEGISIM"][0]["code"] == "1"
        assert result.snapshot_id.startswith("sha256:")
    finally:
        await http.close()


async def test_invalid_filters_name_the_valid_choices_before_any_data_request():
    http, service, upstream = make()
    try:
        with pytest.raises(ValueError, match="filter on: REF_AREA"):
            await query(service, FLOW, filters={"TIME_PERIOD": ["2026-10"]})
        with pytest.raises(ValueError, match="valid codes include"):
            await query(service, FLOW, filters={"DEGISIM": ["9"]})
        with pytest.raises(ValueError, match="2024-Q1"):
            await query(service, FLOW, start_period="last year")
        with pytest.raises(ValueError, match="Choose a dataflow"):
            await query(service, last_n=1)
        assert not any("/data/" in call.url.path for call in upstream.calls)
    finally:
        await http.close()


async def test_no_results_is_an_empty_answer():
    http, service, _ = make(Upstream(data_status=404))
    try:
        result = await query(service, FLOW, last_n=1)
        assert result.status == "empty" and result.complete and result.rows == []
    finally:
        await http.close()


async def test_a_rejected_key_is_reported_without_retrying():
    upstream = Upstream(token_status=500)
    http, service, _ = make(upstream)
    try:
        with pytest.raises(SourceError) as error:
            await query(service)
        assert error.value.code == "sdmx_key_rejected"
        assert KEY not in str(error.value)
        assert len(upstream.calls) == 1
    finally:
        await http.close()


async def test_an_expired_token_is_renewed_once():
    upstream = Upstream()
    http, service, _ = make(upstream)
    try:
        await query(service, FLOW)
        upstream.reject_next_data = True
        result = await query(service, FLOW, last_n=1)
        assert result.status == "ok" and upstream.tokens == 2
    finally:
        await http.close()


async def test_tokens_are_refreshed_before_they_expire():
    upstream = Upstream(expires_in=10)
    http, service, _ = make(upstream)
    try:
        await query(service)
        await query(service, FLOW)
        # A 10 s token is inside the 30 s refresh margin, so each request takes a new one.
        assert upstream.tokens == 2
    finally:
        await http.close()


async def test_credentialed_requests_never_follow_redirects():
    def handler(request):
        if str(request.url) == TOKEN_URL:
            return httpx.Response(200, json={"access_token": "token-1", "expires_in": 300})
        return httpx.Response(302, headers={"location": "https://www.tuik.gov.tr/"})

    http = HttpClient(
        Settings(min_interval_seconds=0, attempts=1, api_key=KEY), httpx.MockTransport(handler)
    )
    try:
        with pytest.raises(SourceError) as error:
            await query(SdmxService(http))
        assert error.value.code == "redirect_error"
    finally:
        await http.close()


async def test_very_long_keys_fall_back_to_local_filtering(monkeypatch):
    monkeypatch.setattr("tuik_mcp.sdmx.service.MAX_KEY", 5)
    http, service, upstream = make()
    try:
        result = await query(service, FLOW, filters={"DEGISIM": ["2"]})
        assert upstream.calls[-1].url.path.endswith("/all")
        assert result.filtered_locally and result.total == 1
        assert result.rows == [{"TIME_PERIOD": "2026-10", "value": "2.1394487381"}]
    finally:
        await http.close()
    assert MAX_KEY == 1500


async def test_output_budget_pages_rows():
    rows = (FIXTURES / "prices-selected.csv").read_text().splitlines()
    body = "\n".join([rows[0], *[rows[1].replace("2026-10", f"20{n:02d}-10") for n in range(60)]])
    http, service, _ = make(Upstream(data=body.encode()), query_max_output_bytes=4096)
    try:
        result = await query(service, FLOW, last_n=100)
        assert result.total == 60 and 0 < len(result.rows) < 60
        assert result.next_offset == len(result.rows)
        assert len(rendered(result.model_dump(mode="json"))) <= 4096
    finally:
        await http.close()


def test_flow_references():
    assert parse_flow("TR:DF_X(1.2)", None) == ("DF_X", "1.2")
    assert parse_flow("DF_X", "1.0") == ("DF_X", "1.0")
    with pytest.raises(ValueError):
        parse_flow("DF_X(1.2)", "1.0")
    with pytest.raises(ValueError):
        parse_flow("../etc", None)
