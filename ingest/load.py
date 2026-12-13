"""Load the manifest and parsed cells into DuckDB (schema raw), replacing what was there.

The data is small (tens of thousands of rows), so every load is a full refresh.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from .manifest import MANIFEST_PATH, ROOT
from .parse_all import PARSED_DIR

WAREHOUSE = ROOT / "data" / "warehouse.duckdb"
CSV_OPTIONS = """header = true, delim = ',', quote = '"', escape = '"'"""

CELL_COLUMNS = {
    "page": "INTEGER",
    "province": "VARCHAR",
    "lgu": "VARCHAR",
    "area": "VARCHAR",
    "psgc_code": "VARCHAR",
    "product": "VARCHAR",
    "brand": "VARCHAR",
    "raw_text": "VARCHAR",
    "price_min": "DOUBLE",
    "price_max": "DOUBLE",
}


def load(warehouse: Path = WAREHOUSE) -> dict[str, int]:
    warehouse.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(warehouse))
    try:
        con.execute("BEGIN")
        con.execute("CREATE SCHEMA IF NOT EXISTS raw")
        con.execute(
            f"CREATE OR REPLACE TABLE raw.files AS SELECT * FROM read_csv(?, {CSV_OPTIONS}, all_varchar = true)",
            [str(MANIFEST_PATH)],
        )
        files = sorted(PARSED_DIR.glob("*.csv"))
        cols = ", ".join(f"{k} {v}" for k, v in CELL_COLUMNS.items())
        con.execute(f"CREATE OR REPLACE TABLE raw.price_cells (file_id VARCHAR, {cols})")
        if files:
            types = "{" + ", ".join(f"'{k}': '{v}'" for k, v in CELL_COLUMNS.items()) + "}"
            con.execute(
                f"""
                INSERT INTO raw.price_cells
                SELECT regexp_extract(filename, '([0-9a-f]{{64}})\\.csv$', 1) AS file_id, {", ".join(CELL_COLUMNS)}
                FROM read_csv(?, {CSV_OPTIONS}, columns = {types}, filename = true)
                """,
                [[str(f) for f in files]],
            )
        mismatches = con.execute("""
            with actual as (
                select file_id, count(*) as cells from raw.price_cells group by file_id
            )
            select file_id from raw.files f full join actual a using (file_id)
            where f.file_id is null or
                (parse_status = 'ok' and (cells is null or cells is distinct from try_cast(cebu_cells as bigint)))
                or (parse_status is distinct from 'ok' and cells is not null)
        """).fetchall()
        if mismatches:
            raise ValueError(f"Parsed CSV counts disagree with manifest for {len(mismatches)} files, first {mismatches[0][0]}")
        con.execute("COMMIT")
        return {
            "files": con.execute("SELECT count(*) FROM raw.files").fetchone()[0],
            "price_cells": con.execute("SELECT count(*) FROM raw.price_cells").fetchone()[0],
        }
    finally:
        con.close()


DASHBOARD_DB = ROOT / "data" / "dashboard.duckdb"


def export_marts(warehouse: Path = WAREHOUSE, target: Path = DASHBOARD_DB, storage_version: str = "v1.0.0") -> list[str]:
    """Copy the marts into a small DuckDB file the dashboard can read.

    Evidence bundles an older DuckDB that can't open files written by DuckDB 2.x,
    so the copy is written in an older storage format.
    """
    target.unlink(missing_ok=True)
    con = duckdb.connect()
    try:
        con.execute(f"ATTACH '{warehouse}' AS warehouse (READ_ONLY)")
        con.execute(f"ATTACH '{target}' AS dash (STORAGE_VERSION '{storage_version}')")
        con.execute("CREATE SCHEMA dash.marts")
        tables = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_catalog = 'warehouse' AND table_schema = 'marts' ORDER BY 1"
        ).fetchall()]
        for t in tables:
            con.execute(f"CREATE TABLE dash.marts.{t} AS SELECT * FROM warehouse.marts.{t}")
        con.execute("DETACH dash")
        return tables
    finally:
        con.close()
