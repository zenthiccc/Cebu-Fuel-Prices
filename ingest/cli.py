"""Command line entry point: `uv run python -m ingest.cli <command>`."""

from __future__ import annotations

import argparse
import sys


def cmd_scrape(args: argparse.Namespace) -> int:
    from .download import Blocked, sync

    try:
        rep = sync(limit=args.limit)
    except Blocked as exc:
        print(f"STOPPED: the source refused the request ({exc}). Not retrying.", file=sys.stderr)
        return 2
    print(f"index lists {rep.listed} reports; already had {rep.already_have}; "
          f"downloaded {len(rep.downloaded)} new; {len(rep.duplicates)} duplicate files; "
          f"{len(rep.failed)} failed")
    for url, sha in rep.duplicates:
        print(f"  duplicate of {sha[:12]}: {url}")
    for url, reason in rep.failed:
        print(f"  FAILED {url}: {reason}")
    if rep.failed and (rep.downloaded or rep.duplicates):
        return 3  # CI can preserve partial progress before failing the run.
    return 1 if rep.failed else 0


def cmd_parse(args: argparse.Namespace) -> int:
    from collections import Counter

    from .parse_all import parse_manifest

    done = parse_manifest(only_unparsed=args.new)
    counts = Counter(r.parse_status for r in done)
    print(f"parsed {len(done)} files: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    reasons = Counter(r.parse_note.split(";")[0][:110] for r in done if r.parse_status == "failed")
    for reason, n in reasons.most_common(25):
        print(f"  {n:4d}  {reason}")
    if args.new and counts["failed"]:
        # A new report that doesn't parse is news (a new layout?); a full re-parse
        # always has the old scans failing, so only --new reports it in the exit code.
        for r in done:
            if r.parse_status == "failed":
                print(f"NEW REPORT FAILED: week {r.week_start}: {r.parse_note}", file=sys.stderr)
        return 1
    return 0


def cmd_load(args: argparse.Namespace) -> int:
    from .load import WAREHOUSE, load

    counts = load()
    print(f"loaded {counts['files']} files and {counts['price_cells']} price cells into {WAREHOUSE}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    from .load import DASHBOARD_DB, export_marts

    tables = export_marts()
    print(f"exported {len(tables)} mart tables to {DASHBOARD_DB}")
    return 0


def cmd_fixtures(args: argparse.Namespace) -> int:
    """Put the test fixture PDFs in tests/fixtures: copy from data/raw, else download (sha256-checked)."""
    import csv
    import hashlib
    import shutil

    from .download import PoliteClient
    from .manifest import ROOT, read_manifest

    fixtures = ROOT / "tests" / "fixtures"
    raw = {r.file_id: ROOT / r.raw_path for r in read_manifest()}
    client = None
    try:
        for row in csv.DictReader((fixtures / "sources.csv").open()):
            dst = fixtures / row["fixture"]
            if dst.exists() and hashlib.sha256(dst.read_bytes()).hexdigest() == row["sha256"]:
                continue
            src = raw.get(row["sha256"])
            if src is not None and src.exists():
                shutil.copyfile(src, dst)
            else:
                client = client or PoliteClient()
                resp = client.get(row["source_url"])
                resp.raise_for_status()
                dst.write_bytes(resp.content)
            if hashlib.sha256(dst.read_bytes()).hexdigest() != row["sha256"]:
                print(f"{row['fixture']}: sha256 mismatch; the source file changed", file=sys.stderr)
                return 1
            print(f"fetched {row['fixture']}")
    finally:
        if client:
            client.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="ingest")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scrape", help="fetch the index and download new reports")
    s.add_argument("--limit", type=int, help="download at most N new files")
    s.set_defaults(func=cmd_scrape)
    s = sub.add_parser("parse", help="parse archived reports and record status in the manifest")
    s.add_argument("--new", action="store_true", help="only files without a parse_status; exit 1 if any of them fails")
    s.set_defaults(func=cmd_parse)
    s = sub.add_parser("load", help="load manifest and parsed cells into data/warehouse.duckdb (schema raw)")
    s.set_defaults(func=cmd_load)
    s = sub.add_parser("export", help="copy the dbt marts to data/dashboard.duckdb for the dashboard")
    s.set_defaults(func=cmd_export)
    s = sub.add_parser("fixtures", help="re-fetch the test fixture PDFs from DOE (sha256-checked)")
    s.set_defaults(func=cmd_fixtures)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
