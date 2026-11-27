"""manifest.csv: one row per downloaded report file (committed to git)."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT / "manifest.csv"
RAW_DIR = ROOT / "data" / "raw"


@dataclass
class ManifestRow:
    file_id: str  # sha256 of the file bytes
    source_url: str
    index_label: str
    index_year: int
    week_start: str  # ISO date
    week_end: str  # ISO date, or "" when the label is a single date
    first_seen_at: str  # when the index first listed this URL (UTC, ISO)
    downloaded_at: str
    file_type: str  # pdf, xlsx, ... from the file's magic bytes
    size_bytes: int
    raw_path: str  # relative to the repo root
    layout_version: str = ""
    parse_status: str = ""  # ok | failed | no_cebu | "" (not parsed yet)
    parse_note: str = ""
    cebu_cells: int = 0


FIELDNAMES = [f.name for f in fields(ManifestRow)]
_INT_FIELDS = {"index_year", "size_bytes", "cebu_cells"}


def read_manifest(path: Path = MANIFEST_PATH) -> list[ManifestRow]:
    if not path.exists():
        return []
    with path.open(newline="") as fh:
        rows = []
        for rec in csv.DictReader(fh):
            for k in _INT_FIELDS:
                rec[k] = int(rec[k] or 0)
            rows.append(ManifestRow(**rec))
        return rows


def write_manifest(rows: list[ManifestRow], path: Path = MANIFEST_PATH) -> None:
    rows = sorted(rows, key=lambda r: (r.week_start, r.source_url))
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDNAMES, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow(asdict(r))
    tmp.replace(path)
