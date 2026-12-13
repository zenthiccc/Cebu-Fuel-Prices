"""Download every report the index lists that the manifest doesn't have yet.

Politeness rules (PLAN.md): one index fetch per run, about one request per
second, an honest User-Agent, and never a second download of a known URL.
A 401/403/429, a captcha or a login page stops the run.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import time
from io import BytesIO
from dataclasses import dataclass, field

import httpx
import pdfplumber

from . import USER_AGENT
from .manifest import RAW_DIR, ROOT, ManifestRow, read_manifest, write_manifest
from .scrape_index import INDEX_URL, IndexEntry, parse_index

REQUEST_INTERVAL_S = 1.0
MAX_BYTES = 32 * 1024 * 1024
HOSTS = {"doe.gov.ph", "prod-cms.doe.gov.ph", "d24qbtp4vooyzi.cloudfront.net"}
ALIASES = ROOT / "data" / "report_aliases.json"


class Blocked(RuntimeError):
    """The source refused us. Stop and report; never work around it."""


@dataclass
class DownloadReport:
    listed: int = 0
    already_have: int = 0
    downloaded: list[ManifestRow] = field(default_factory=list)
    duplicates: list[tuple[str, str]] = field(default_factory=list)  # (url, sha of known file)
    failed: list[tuple[str, str]] = field(default_factory=list)  # (url, reason)


def sniff_type(data: bytes) -> str:
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        return "xlsx"  # or another OOXML/zip container; checked at parse time
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        return "xls"
    if data[:1024].lstrip().lower().startswith((b"<!doctype html", b"<html")):
        return "html"
    if data.startswith((b"\x89PNG", b"\xff\xd8\xff")):
        return "image"
    return "unknown"


def _check_blocked(head: bytes, url: httpx.URL) -> None:
    if head.startswith(b"%PDF"):
        return
    if re.search(rb"""captcha|\b(?:sign|log)[\s-]*in\b|type\s*=\s*["']?password\b""", head, re.I):
        raise Blocked(f"captcha or login page at {url}")


def _pdf_error(data: bytes) -> str | None:
    """Check document structure without requiring text or a recognized DOE layout."""
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
        return f"incomplete or non-PDF response ({sniff_type(data)})"
    try:
        with pdfplumber.open(BytesIO(data)) as pdf:
            if not pdf.pages:
                return "PDF contains no pages"
    except Exception as exc:
        # PDF readers can raise several exception types for damaged objects.
        return f"unreadable PDF ({type(exc).__name__}): {exc}"
    return None


class PoliteClient:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
            transport=transport,
            timeout=httpx.Timeout(60.0, connect=20.0),
        )
        self._last = 0.0

    def get(self, url: str) -> httpx.Response:
        target = httpx.URL(url)
        for _ in range(6):
            if (target.scheme != "https" or target.host not in HOSTS
                    or target.port is not None or target.userinfo):
                raise httpx.RequestError(f"unapproved report destination: {target.host}")
            wait = self._last + REQUEST_INTERVAL_S - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            with self._client.stream("GET", target) as resp:
                if resp.status_code in (401, 403, 429):
                    raise Blocked(f"HTTP {resp.status_code} from {target}")
                body = bytearray()
                for chunk in resp.iter_bytes(chunk_size=65536):
                    if len(body) < 65536:
                        _check_blocked(bytes(body) + chunk, target)
                    if resp.status_code != 200:
                        break  # only inspect the first chunk of errors and redirects
                    if len(body) + len(chunk) > MAX_BYTES:
                        raise httpx.RequestError("response exceeds size limit")
                    body.extend(chunk)
                if resp.has_redirect_location:
                    target = target.join(resp.headers["location"])
                    continue
                resp.raise_for_status()
                if resp.status_code != 200:
                    raise httpx.RequestError(f"unexpected HTTP {resp.status_code}")
                return httpx.Response(200, content=bytes(body), request=resp.request)
        raise httpx.TooManyRedirects("too many report redirects")

    def close(self) -> None:
        self._client.close()


def _now() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()


def fetch_index(client: PoliteClient) -> list[IndexEntry]:
    resp = client.get(INDEX_URL)
    resp.raise_for_status()
    return parse_index(resp.text)


def sync(limit: int | None = None) -> DownloadReport:
    rows = read_manifest()
    known_urls = {r.source_url for r in rows}
    known_shas = {r.file_id for r in rows}
    aliases = json.loads(ALIASES.read_text()) if ALIASES.exists() else {}
    known_urls.update(url for url, sha in aliases.items() if sha in known_shas)
    report = DownloadReport()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    client = PoliteClient()
    try:
        entries = fetch_index(client)
        report.listed = len(entries)
        todo = []
        for entry in entries:
            if entry.url not in known_urls:
                todo.append(entry)
                known_urls.add(entry.url)
        report.already_have = len(entries) - len(todo)
        if limit is not None:
            todo = todo[:limit]
        seen_at = _now()
        for i, e in enumerate(todo, 1):
            try:
                resp = client.get(e.url)
                resp.raise_for_status()
            except (httpx.HTTPError, httpx.InvalidURL) as exc:
                report.failed.append((e.url, f"{type(exc).__name__}: {exc}"))
                continue
            data = resp.content
            if error := _pdf_error(data):
                report.failed.append((e.url, error))
                continue
            sha = hashlib.sha256(data).hexdigest()
            if sha in known_shas:
                aliases[e.url] = sha
                report.duplicates.append((e.url, sha))
                continue
            ftype = sniff_type(data)
            path = RAW_DIR / f"{e.week_start.isoformat()}_{sha[:12]}.{ftype}"
            path.write_bytes(data)
            row = ManifestRow(
                file_id=sha,
                source_url=e.url,
                index_label=e.label,
                index_year=e.year,
                week_start=e.week_start.isoformat(),
                week_end=e.week_end.isoformat() if e.week_end else "",
                first_seen_at=seen_at,
                downloaded_at=_now(),
                file_type=ftype,
                size_bytes=len(data),
                raw_path=str(path.relative_to(ROOT)),
            )
            rows.append(row)
            known_shas.add(sha)
            report.downloaded.append(row)
            if i % 25 == 0:
                write_manifest(rows)  # checkpoint so an interrupted backfill keeps its progress
                print(f"  {i}/{len(todo)} downloaded", flush=True)
    finally:
        client.close()
        write_manifest(rows)
        if report.duplicates:
            tmp = ALIASES.with_suffix(".tmp")
            tmp.write_text(json.dumps(aliases, indent=2, sort_keys=True) + "\n")
            tmp.replace(ALIASES)
    return report
