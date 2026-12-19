"""Where the price data comes from, and keeping a local copy current.

The pipeline in this repository publishes its marts as one DuckDB file on GitHub Pages
(`data/cebu-fuel-prices.duckdb`, rebuilt every Friday). The server either opens a local
file you point it at (`CEBU_FUEL_DB`) or downloads that file into a cache folder and
re-checks it with a conditional GET once the copy is older than the refresh interval.

A download is only made current after it opens as DuckDB and has every table and column
the server reads, so a broken publish never replaces a working copy. If the source
can't be reached, the server keeps answering from the cached copy and says so.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import sys
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import httpx

from . import __version__

log = logging.getLogger(__name__)

DEFAULT_DATA_URL = "https://zenthiccc.github.io/Cebu-Fuel-Prices/data/cebu-fuel-prices.duckdb"
DEFAULT_REFRESH_HOURS = 6.0
MAX_DOWNLOAD_BYTES = 64 * 1024 * 1024
DATA_FILE_NAME = "cebu-fuel-prices.duckdb"

# Every table and column the queries read. The pipeline's dbt marts must keep these.
REQUIRED_COLUMNS: dict[str, set[str]] = {
    "dim_area": {"area_name", "psgc_code", "lgu_name", "area_type"},
    "dim_brand": {"brand_key", "brand_name"},
    "dim_product": {"product", "product_group", "sort_order"},
    "dim_week": {"week_start", "week_end", "parse_status", "parse_note", "cebu_cells", "source_url", "first_seen_at"},
    "fct_weekly_price": {
        "week_start",
        "area_name",
        "product",
        "brand_key",
        "price_min",
        "price_max",
        "price_mid",
        "has_whole_peso",
    },
    "fct_weekly_common_price": {"week_start", "area_name", "product", "common_price", "overall_min", "overall_max"},
    "fct_week_over_week": {
        "week_start",
        "area_name",
        "product",
        "common_price",
        "prev_week_start",
        "prev_common_price",
        "change",
        "change_pct",
    },
}


class DataUnavailableError(RuntimeError):
    """No usable copy of the data: nothing cached and the source can't be reached or is invalid."""


def default_cache_dir() -> Path:
    """The per-user cache folder, following each OS's convention."""
    if env := os.environ.get("CEBU_FUEL_CACHE_DIR"):
        return Path(env).expanduser()
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "cebu-fuel-mcp"


def validate_database(path: Path) -> None:
    """Raise ValueError unless `path` is a DuckDB file with the marts the server reads."""
    try:
        con = duckdb.connect(str(path), read_only=True)
    except duckdb.Error as exc:
        raise ValueError(f"not a readable DuckDB file: {exc}") from exc
    try:
        rows = con.execute(
            "select table_name, column_name from information_schema.columns where table_schema = 'marts'"
        ).fetchall()
    finally:
        con.close()
    found: dict[str, set[str]] = {}
    for table, column in rows:
        found.setdefault(table, set()).add(column)
    problems = []
    for table, columns in REQUIRED_COLUMNS.items():
        if table not in found:
            problems.append(f"missing table marts.{table}")
        elif missing := columns - found[table]:
            problems.append(f"marts.{table} lacks {', '.join(sorted(missing))}")
    if problems:
        raise ValueError("; ".join(problems))


@dataclass(frozen=True)
class DataStatus:
    """Where the data in use came from and how fresh the copy is."""

    origin: str  # "local file" or the download URL
    path: str
    checked_at: datetime | None  # last time the source confirmed this copy is current; None for a local file
    stale: bool  # True when the last refresh attempt failed and an older copy is in use
    last_error: str | None


class DataStore:
    """Hands out read-only DuckDB cursors over the current copy of the data.

    Thread-safe: sync tools run in worker threads, and each call gets its own cursor.
    """

    def __init__(
        self,
        *,
        db_path: Path | None = None,
        data_url: str = DEFAULT_DATA_URL,
        cache_dir: Path | None = None,
        refresh_hours: float = DEFAULT_REFRESH_HOURS,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._local = db_path
        self._url = data_url
        self._cache_dir = cache_dir or default_cache_dir()
        self._refresh_seconds = refresh_hours * 3600
        self._http = http_client
        self._lock = threading.Lock()
        self._con: duckdb.DuckDBPyConnection | None = None
        self._open_file: Path | None = None
        self._checked_at = 0.0  # monotonic time of the last refresh attempt
        self._last_error: str | None = None
        if not _allowed_url(data_url):
            raise ValueError(f"the data URL must use https: {data_url}")

    @classmethod
    def from_env(cls) -> DataStore:
        db = os.environ.get("CEBU_FUEL_DB")
        return cls(
            db_path=Path(db).expanduser() if db else None,
            data_url=os.environ.get("CEBU_FUEL_DATA_URL", DEFAULT_DATA_URL),
            refresh_hours=float(os.environ.get("CEBU_FUEL_REFRESH_HOURS", DEFAULT_REFRESH_HOURS)),
        )

    # --- paths -----------------------------------------------------------------------------

    @property
    def _meta_file(self) -> Path:
        return self._cache_dir / "current.json"

    def _read_meta(self) -> dict:
        try:
            return json.loads(self._meta_file.read_text())
        except (OSError, ValueError):
            return {}

    @property
    def cached_file(self) -> Path | None:
        """The cached copy in use, if there is one.

        Each download gets a new file name, so a copy that is still open (Windows can't
        replace an open file) is never overwritten; `current.json` names the current one.
        """
        name = self._read_meta().get("file")
        path = self._cache_dir / name if name else None
        return path if path is not None and path.exists() else None

    # --- public API --------------------------------------------------------------------------

    def cursor(self) -> duckdb.DuckDBPyConnection:
        """A new cursor on the current data, refreshing the cached copy first if it's due."""
        with self._lock:
            if self._local is not None:
                if self._con is None:
                    self._con = self._open(self._local)
            elif self._con is None or time.monotonic() - self._checked_at >= self._refresh_seconds:
                self._refresh()
            assert self._con is not None
            return self._con.cursor()

    def status(self) -> DataStatus:
        if self._local is not None:
            return DataStatus("local file", str(self._local), None, False, None)
        meta = self._read_meta()
        checked = meta.get("checked_at")
        return DataStatus(
            origin=self._url,
            path=str(self.cached_file or self._cache_dir),
            checked_at=datetime.fromisoformat(checked) if checked else None,
            stale=self._last_error is not None,
            last_error=self._last_error,
        )

    def close(self) -> None:
        with self._lock:
            if self._con is not None:
                self._con.close()
                self._con = None
                self._open_file = None

    # --- internals ---------------------------------------------------------------------------

    @staticmethod
    def _open(path: Path) -> duckdb.DuckDBPyConnection:
        if not path.exists():
            raise DataUnavailableError(f"data file not found: {path}")
        try:
            validate_database(path)
        except ValueError as exc:
            raise DataUnavailableError(f"{path} isn't usable: {exc}") from exc
        return duckdb.connect(str(path), read_only=True)

    def _refresh(self) -> None:
        """Download the file if it changed; on failure keep (or fall back to) the cached copy."""
        self._checked_at = time.monotonic()
        try:
            self._download()
            self._last_error = None
        except (httpx.HTTPError, ValueError, OSError) as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            log.warning("could not refresh the data from %s: %s", self._url, self._last_error)
            if self._con is None and self.cached_file is None:
                raise DataUnavailableError(
                    f"no cached data and the download failed ({self._last_error}). "
                    "Check the network, or set CEBU_FUEL_DB to a local copy of the data."
                ) from exc
        current = self.cached_file
        if current is not None and current != self._open_file:
            # The old connection isn't closed here: a query in another thread may still be using a
            # cursor on it. It is freed once those cursors are closed.
            self._con, self._open_file = self._open(current), current
            self._prune_cache(keep=current)

    def _download(self) -> None:
        """Conditional GET into the cache; a changed file is validated, then becomes current."""
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        meta = self._read_meta() if self.cached_file is not None else {}
        headers = {"User-Agent": f"cebu-fuel-mcp/{__version__} (+https://github.com/zenthiccc/Cebu-Fuel-Prices)"}
        if etag := meta.get("etag"):
            headers["If-None-Match"] = etag
        if modified := meta.get("last_modified"):
            headers["If-Modified-Since"] = modified

        client = self._http or httpx.Client(timeout=30, follow_redirects=True)
        target = self._cache_dir / f"data-{time.time_ns()}.duckdb"
        tmp = target.with_suffix(".part")
        try:
            with client.stream("GET", self._url, headers=headers) as resp:
                if resp.status_code == 304:
                    self._write_meta({**meta, "checked_at": _now()})
                    return
                resp.raise_for_status()
                if not _allowed_url(str(resp.url)):
                    raise ValueError(f"refusing a non-https redirect to {resp.url}")
                size = 0
                with tmp.open("wb") as fh:
                    for chunk in resp.iter_bytes():
                        size += len(chunk)
                        if size > MAX_DOWNLOAD_BYTES:
                            raise ValueError(f"the data file is larger than {MAX_DOWNLOAD_BYTES} bytes")
                        fh.write(chunk)
                new_meta = {
                    "file": target.name,
                    "url": self._url,
                    "etag": resp.headers.get("etag"),
                    "last_modified": resp.headers.get("last-modified"),
                    "bytes": size,
                    "downloaded_at": _now(),
                    "checked_at": _now(),
                }
            validate_database(tmp)
            tmp.replace(target)
            self._write_meta(new_meta)
            log.info("downloaded %s (%d bytes)", self._url, size)
        finally:
            tmp.unlink(missing_ok=True)
            if self._http is None:
                client.close()

    def _prune_cache(self, keep: Path) -> None:
        """Delete older downloads; one still open elsewhere (Windows) is left for next time."""
        for old in self._cache_dir.glob("data-*.duckdb"):
            if old != keep:
                with contextlib.suppress(OSError):
                    old.unlink()

    def _write_meta(self, meta: dict) -> None:
        tmp = self._meta_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, indent=2))
        tmp.replace(self._meta_file)


def _allowed_url(url: str) -> bool:
    # Plain http only for a server on this machine (tests, a local mirror).
    return url.startswith("https://") or url.startswith(("http://127.0.0.1", "http://localhost"))


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
