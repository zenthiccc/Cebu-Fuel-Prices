"""Download every report the index lists that the manifest doesn't have yet.

Politeness rules (PLAN.md): one index fetch per run, about one request per
second, an honest User-Agent, and never a second download of a known URL.
A 401/403/429, a captcha or a login page stops the run.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import time
from dataclasses import dataclass, field

import httpx

from . import USER_AGENT
from .manifest import RAW_DIR, ROOT, ManifestRow, read_manifest, write_manifest
from .scrape_index import INDEX_URL, IndexEntry, parse_index

REQUEST_INTERVAL_S = 1.0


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


def _check_blocked(resp: httpx.Response) -> None:
    if resp.status_code in (401, 403, 429):
        raise Blocked(f"HTTP {resp.status_code} from {resp.url}")
    head = resp.content[:20000].lower()
    if sniff_type(resp.content) == "html" and (b"captcha" in head or b"sign in" in head or b"login" in head):
        raise Blocked(f"captcha or login page at {resp.url}")


class PoliteClient:
    def __init__(self) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
            timeout=httpx.Timeout(60.0, connect=20.0),
        )
        self._last = 0.0

    def get(self, url: str) -> httpx.Response:
        wait = self._last + REQUEST_INTERVAL_S - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            resp = self._client.get(url)
        finally:
            self._last = time.monotonic()
        _check_blocked(resp)
        return resp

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
    report = DownloadReport()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    client = PoliteClient()
    try:
        entries = fetch_index(client)
        report.listed = len(entries)
        todo = [e for e in entries if e.url not in known_urls]
        report.already_have = len(entries) - len(todo)
        if limit is not None:
            todo = todo[:limit]
        seen_at = _now()
        for i, e in enumerate(todo, 1):
            try:
                resp = client.get(e.url)
                resp.raise_for_status()
            except Blocked:
                write_manifest(rows)
                raise
            except httpx.HTTPError as exc:
                report.failed.append((e.url, f"{type(exc).__name__}: {exc}"))
                continue
            data = resp.content
            sha = hashlib.sha256(data).hexdigest()
            if sha in known_shas:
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
            known_urls.add(e.url)
            known_shas.add(sha)
            report.downloaded.append(row)
            if i % 25 == 0:
                write_manifest(rows)  # checkpoint so an interrupted backfill keeps its progress
                print(f"  {i}/{len(todo)} downloaded", flush=True)
    finally:
        client.close()
        write_manifest(rows)
    return report
