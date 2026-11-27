"""Parse every archived report and record the outcome in the manifest.

Each file ends as one of:
  ok       parsed; Cebu cells written to data/parsed/<file_id>.csv (committed to git,
           so a scheduled run only parses new reports and needs no old PDFs)
  no_cebu  parsed; the report has no Cebu rows (e.g. the Bohol-only reports)
  failed   not parsed; parse_note says why
"""

from __future__ import annotations

import csv
import re
import traceback
from concurrent.futures import ProcessPoolExecutor
from dataclasses import astuple, fields
from pathlib import Path

from .manifest import ROOT, ManifestRow, read_manifest, write_manifest
from .parse_pdf import LayoutError, PriceCell, parse_pdf

PARSED_DIR = ROOT / "data" / "parsed"
CELL_FIELDS = [f.name for f in fields(PriceCell)]


def _parse_one(row: ManifestRow) -> tuple[str, str, str, str, int, list[tuple]]:
    """Return (file_id, status, layout, note, n_cells, cells). Runs in a worker process."""
    path = ROOT / row.raw_path
    m = re.search(r"\(Province of ([^)]+)\)", row.index_label, re.I)
    if m and m.group(1).strip().lower() != "cebu":
        return row.file_id, "no_cebu", "", f"index label says the report covers {m.group(1).strip()} only", 0, []
    if row.file_type != "pdf":
        return row.file_id, "failed", "", f"file is {row.file_type}, not a PDF", 0, []
    try:
        result = parse_pdf(path)
    except LayoutError as exc:
        return row.file_id, "failed", "", f"layout: {exc}", 0, []
    except Exception as exc:  # a crash is a failure with a reason, never a silent skip
        tb = traceback.format_exception_only(exc)[-1].strip()
        return row.file_id, "failed", "", f"error: {tb}", 0, []
    cells = [astuple(c) for c in result.cells]
    note = "; ".join(result.notes)
    if result.monitoring_period:
        note = f"period: {result.monitoring_period}" + (f"; {note}" if note else "")
    if not any(p.strip().lower() == "cebu" for p in result.provinces):
        return row.file_id, "no_cebu", result.layout_version, f"provinces: {', '.join(result.provinces)}", 0, []
    return row.file_id, "ok", result.layout_version, note, len(cells), cells


def parse_manifest(only_unparsed: bool = False, workers: int = 6) -> list[ManifestRow]:
    rows = read_manifest()
    todo = [r for r in rows if not (only_unparsed and r.parse_status)]
    missing = [r.raw_path for r in todo if not (ROOT / r.raw_path).exists()]
    if missing:
        # CI keeps no raw PDFs; re-parsing without them would overwrite good results.
        raise FileNotFoundError(f"{len(missing)} raw files are missing (first: {missing[0]}); "
                                "run `scrape` first or use `parse --new`")
    PARSED_DIR.mkdir(parents=True, exist_ok=True)
    by_id = {r.file_id: r for r in rows}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for file_id, status, layout, note, n, cells in pool.map(_parse_one, todo, chunksize=4):
            r = by_id[file_id]
            r.parse_status, r.layout_version, r.parse_note, r.cebu_cells = status, layout, note, n
            out = PARSED_DIR / f"{file_id}.csv"
            if status == "ok":
                with out.open("w", newline="") as fh:
                    w = csv.writer(fh, lineterminator="\n")
                    w.writerow(CELL_FIELDS)
                    w.writerows(cells)
            elif out.exists():
                out.unlink()
    write_manifest(rows)
    return todo


def parsed_path(file_id: str) -> Path:
    return PARSED_DIR / f"{file_id}.csv"
