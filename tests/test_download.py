from datetime import date
from pathlib import Path

import httpx
import pytest

from ingest import download as d
from ingest import cli, manifest

URL = "https://prod-cms.doe.gov.ph/report"
PDF = (Path(__file__).parent / "fixtures/doe_visayas_2026-11-17.pdf").read_bytes()
BROKEN = b"%PDF-1.7\nbody\n%%EOF\n"


@pytest.fixture
def mock_client(monkeypatch):
    monkeypatch.setattr(d, "REQUEST_INTERVAL_S", 0)
    clients = []

    def create(handler):
        client = d.PoliteClient(httpx.MockTransport(handler))
        clients.append(client)
        return client

    yield create
    for client in clients:
        client.close()


@pytest.mark.parametrize("url", ["http://doe.gov.ph", "https://example.org", "https://doe.gov.ph:1234"])
def test_destinations(mock_client, url):
    calls = []

    def redirect(request):
        calls.append(str(request.url))
        return httpx.Response(302, headers={"Location": url})

    client = mock_client(redirect)
    for start in (url, URL):
        with pytest.raises(httpx.RequestError, match="unapproved"):
            client.get(start)
    assert calls == [URL]


@pytest.mark.parametrize("status,body", [
    (403, b""), (200, b"<html>captcha"), (200, b"<html>login"),
    (503, b"<html>CAPTCHA</html>"), (200, b"<form>Sign in</form>"),
    (200, b'<input type="password">'),
])
def test_blocked(mock_client, status, body):
    client = mock_client(lambda _: httpx.Response(status, content=body))
    with pytest.raises(d.Blocked):
        client.get(URL)


def test_limit(mock_client, monkeypatch):
    monkeypatch.setattr(d, "MAX_BYTES", 8)
    with pytest.raises(httpx.RequestError, match="size"):
        mock_client(lambda _: httpx.Response(200, content=PDF)).get(URL)


@pytest.fixture
def reports(tmp_path, monkeypatch):
    monkeypatch.setattr(d, "REQUEST_INTERVAL_S", 0)
    path = tmp_path / "manifest.csv"
    monkeypatch.setattr(d, "ROOT", tmp_path)
    monkeypatch.setattr(d, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(d, "ALIASES", tmp_path / "aliases.json")
    monkeypatch.setattr(d, "read_manifest", lambda: manifest.read_manifest(path))
    monkeypatch.setattr(d, "write_manifest", lambda rows: manifest.write_manifest(rows, path))
    entries = [d.IndexEntry(2026, "December 1", URL, date(2026, 12, 1), None, None)]
    monkeypatch.setattr(d, "fetch_index", lambda client: entries)
    return entries


def test_retry_invalid_and_remember_duplicate(reports, monkeypatch):
    entries = reports
    bodies = iter([b"<html>temporary outage", b"%PDF-1.7", BROKEN, PDF, PDF])
    client = d.PoliteClient
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=next(bodies)))
    monkeypatch.setattr(d, "PoliteClient", lambda: client(transport))
    for _ in range(3):
        assert d.sync().failed
        assert not d.read_manifest()
    assert len(d.sync().downloaded) == 1
    entries.extend([d.IndexEntry(2026, "December 1", URL + "2", date(2026, 12, 1), None, None)] * 2)
    assert len(d.sync().duplicates) == 1
    assert d.sync().already_have == 3
    assert len(d.read_manifest()) == 1


@pytest.mark.parametrize("blocked", [True, False])
def test_batch_progress_and_stop(reports, monkeypatch, blocked):
    reports.extend(d.IndexEntry(2026, "December 8", URL + suffix, date(2026, 12, 8), None, None)
                   for suffix in ("2", "3"))
    calls = []

    def handler(request):
        calls.append(str(request.url))
        if str(request.url) == URL + "2":
            return httpx.Response(503, content=b"captcha" if blocked else b"unavailable")
        return httpx.Response(200, content=PDF)

    client = d.PoliteClient
    monkeypatch.setattr(d, "PoliteClient", lambda: client(httpx.MockTransport(handler)))
    assert cli.main(["scrape"]) == (2 if blocked else 3)
    assert calls == ([URL, URL + "2"] if blocked else [URL, URL + "2", URL + "3"])
    assert [row.source_url for row in d.read_manifest()] == [URL]
    if not blocked:
        calls.clear()
        assert cli.main(["scrape"]) == 1
        assert calls == [URL + "2"]
