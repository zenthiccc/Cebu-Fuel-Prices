"""The server against the pipeline's real output, so a change to the dbt marts can't break it unnoticed.

Runs when the pipeline has built `data/dashboard.duckdb` (locally after `ingest.cli export`, and in the
weekly workflow) or when CEBU_FUEL_TEST_DB points at a copy; skipped otherwise.
"""

import os
from datetime import date
from pathlib import Path

import pytest

from cebu_fuel_mcp import queries
from cebu_fuel_mcp.data import DataStore, validate_database
from cebu_fuel_mcp.models import PRODUCTS

REAL_DB = Path(os.environ.get("CEBU_FUEL_TEST_DB", Path(__file__).parents[2] / "data" / "dashboard.duckdb"))
pytestmark = pytest.mark.skipif(not REAL_DB.exists(), reason=f"no pipeline output at {REAL_DB}")


@pytest.fixture(scope="module")
def real():
    store = DataStore(db_path=REAL_DB)
    cur = store.cursor()
    yield cur
    cur.close()
    store.close()


def test_schema_matches_what_the_server_reads():
    validate_database(REAL_DB)


def test_products_match_the_enum(real):
    assert (
        tuple(r[0] for r in real.execute("select product from marts.dim_product order by sort_order").fetchall())
        == PRODUCTS
    )


def test_readme_headline_figures(real):
    """The README's result: Cebu City diesel COMMON PHP 55.95 (week of 2026-02-24) to 149.50 (2026-04-07)."""
    history = queries.price_history(real, "Cebu City", "DIESEL", date(2026, 2, 24), date(2026, 4, 7))
    by_week = {p.week_start: p.common_price for p in history.points}
    assert by_week[date(2026, 2, 24)] == 55.95
    assert by_week[date(2026, 4, 7)] == 149.5


def test_every_tool_answers_on_real_data(real):
    queries.list_areas(real)
    latest = queries.latest_prices(real, "Cebu City")
    assert latest.products
    queries.price_history(real, "Cebu City", "RON 91")
    queries.compare_brands(real, "Cebu City", "DIESEL")
    ranking = queries.rank_areas(real, "DIESEL")
    assert ranking.areas
    queries.fill_up_cost(real, "RON 91", 40)
    queries.weekly_changes(real)
    cov = queries.coverage(real, "local file", None, False)
    assert cov.continuous_since == date(2023, 2, 21)
