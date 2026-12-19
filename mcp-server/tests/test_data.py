"""Downloading, validating and caching the published data file."""

from pathlib import Path

import duckdb
import httpx
import pytest

from cebu_fuel_mcp.data import DataStore, DataUnavailableError, validate_database

URL = "https://example.test/cebu-fuel-prices.duckdb"


class FakeSource:
    """Serves the data file with an ETag, or 304, or an error, and counts requests."""

    def __init__(self, body: bytes, etag: str = '"v1"'):
        self.body, self.etag = body, etag
        self.fail: Exception | None = None
        self.status = 200
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail:
            raise self.fail
        if self.status != 200:
            return httpx.Response(self.status)
        if request.headers.get("if-none-match") == self.etag:
            return httpx.Response(304)
        return httpx.Response(200, content=self.body, headers={"etag": self.etag})


@pytest.fixture
def body(db_path) -> bytes:
    return Path(db_path).read_bytes()


def make_store(tmp_path, source, refresh_hours=6.0) -> DataStore:
    client = httpx.Client(transport=httpx.MockTransport(source))
    return DataStore(data_url=URL, cache_dir=tmp_path / "cache", refresh_hours=refresh_hours, http_client=client)


def count_areas(store) -> int:
    cur = store.cursor()
    try:
        return cur.execute("select count(*) from marts.dim_area").fetchone()[0]
    finally:
        cur.close()


def test_downloads_once_then_reuses_the_cache(tmp_path, body):
    source = FakeSource(body)
    store = make_store(tmp_path, source)
    assert count_areas(store) == 5
    assert count_areas(store) == 5
    assert len(source.requests) == 1  # second call is inside the refresh interval
    assert "cebu-fuel-mcp/" in source.requests[0].headers["user-agent"]
    status = store.status()
    assert status.origin == URL and not status.stale and status.checked_at is not None
    store.close()


def test_revalidates_with_etag_after_the_interval(tmp_path, body):
    source = FakeSource(body)
    store = make_store(tmp_path, source, refresh_hours=0)
    count_areas(store)
    count_areas(store)
    assert len(source.requests) == 2
    assert source.requests[1].headers["if-none-match"] == '"v1"'
    assert len(list((tmp_path / "cache").glob("data-*.duckdb"))) == 1
    store.close()


def test_a_new_version_replaces_the_old_and_old_files_are_pruned(tmp_path, body, db_path):
    source = FakeSource(body)
    store = make_store(tmp_path, source, refresh_hours=0)
    assert count_areas(store) == 5
    newer = tmp_path / "newer.duckdb"
    newer.write_bytes(body)
    con = duckdb.connect(str(newer))
    con.execute("insert into marts.dim_area values ('Oslob', '0702235000', 'Oslob', 'municipality', false)")
    con.close()
    source.body, source.etag = newer.read_bytes(), '"v2"'
    assert count_areas(store) == 6
    assert len(list((tmp_path / "cache").glob("data-*.duckdb"))) == 1
    store.close()


def test_a_broken_download_never_replaces_a_good_copy(tmp_path, body):
    source = FakeSource(body)
    store = make_store(tmp_path, source, refresh_hours=0)
    count_areas(store)
    source.body, source.etag = b"<html>not a database</html>", '"broken"'
    assert count_areas(store) == 5
    assert store.status().stale
    assert "not a readable DuckDB file" in store.status().last_error
    store.close()


def test_network_failure_falls_back_to_the_cache_across_restarts(tmp_path, body):
    source = FakeSource(body)
    first = make_store(tmp_path, source)
    count_areas(first)
    first.close()
    source.fail = httpx.ConnectError("offline")
    second = make_store(tmp_path, source)  # a new process: nothing open yet, but a cached copy on disk
    assert count_areas(second) == 5
    assert second.status().stale
    second.close()


def test_no_cache_and_no_network_is_a_clear_error(tmp_path, body):
    source = FakeSource(body)
    source.fail = httpx.ConnectError("offline")
    store = make_store(tmp_path, source)
    with pytest.raises(DataUnavailableError, match="CEBU_FUEL_DB"):
        store.cursor()


def test_http_errors_are_not_cached(tmp_path, body):
    source = FakeSource(body)
    source.status = 404
    store = make_store(tmp_path, source)
    with pytest.raises(DataUnavailableError, match="404"):
        store.cursor()
    assert not list((tmp_path / "cache").glob("data-*"))


def test_oversized_downloads_are_refused(tmp_path, body, monkeypatch):
    monkeypatch.setattr("cebu_fuel_mcp.data.MAX_DOWNLOAD_BYTES", 1000)
    store = make_store(tmp_path, FakeSource(body))
    with pytest.raises(DataUnavailableError, match="larger than"):
        store.cursor()


def test_plain_http_urls_are_refused(tmp_path):
    with pytest.raises(ValueError, match="https"):
        DataStore(data_url="http://example.test/data.duckdb", cache_dir=tmp_path)


def test_validate_database_names_what_is_missing(tmp_path):
    path = tmp_path / "partial.duckdb"
    con = duckdb.connect(str(path))
    con.execute("create schema marts; create table marts.dim_area (area_name varchar)")
    con.close()
    with pytest.raises(ValueError) as exc:
        validate_database(path)
    assert "marts.dim_area lacks area_type, lgu_name, psgc_code" in str(exc.value)
    assert "missing table marts.fct_weekly_price" in str(exc.value)


def test_local_file_mode_never_touches_the_network(db_path):
    store = DataStore(
        db_path=db_path,
        http_client=httpx.Client(transport=httpx.MockTransport(lambda r: pytest.fail("no request expected"))),
    )
    assert count_areas(store) == 5
    assert store.status().origin == "local file"
    store.close()


def test_from_env(monkeypatch, db_path):
    monkeypatch.setenv("CEBU_FUEL_DB", str(db_path))
    store = DataStore.from_env()
    assert count_areas(store) == 5
    store.close()


def test_a_refresh_does_not_break_a_query_in_flight(tmp_path, body):
    source = FakeSource(body)
    store = make_store(tmp_path, source, refresh_hours=0)
    in_flight = store.cursor()
    newer = tmp_path / "newer.duckdb"
    newer.write_bytes(body)
    con = duckdb.connect(str(newer))
    con.execute("insert into marts.dim_area values ('Oslob', '0702235000', 'Oslob', 'municipality', false)")
    con.close()
    source.body, source.etag = newer.read_bytes(), '"v2"'
    assert count_areas(store) == 6  # the refresh swapped in the new copy
    assert in_flight.execute("select count(*) from marts.dim_area").fetchone()[0] == 5  # old cursor still works
    in_flight.close()
    store.close()
