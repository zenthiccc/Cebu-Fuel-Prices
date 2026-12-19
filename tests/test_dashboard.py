from pathlib import Path

import duckdb
import pytest


def home_query(name):
    page = (Path(__file__).parents[1] / "dashboard/pages/index.md").read_text()
    return page.split(f"```sql {name}\n", 1)[1].split("```", 1)[0]


@pytest.fixture
def warehouse():
    with duckdb.connect() as con:
        con.execute("create schema warehouse")
        con.execute("""
            create table warehouse.common_price (
                week_start date, area_name varchar, product varchar,
                common_price double, overall_min double, overall_max double
            )
        """)
        con.execute("""
            insert into warehouse.common_price values
                ('2026-11-17', 'Cebu City', 'RON 91', 71, 70.70, 76.50),
                ('2026-11-17', 'Cebu City', 'DIESEL', 87, 85.40, 89.10),
                ('2026-12-15', 'Cebu City', 'RON 91', null, 66.40, 68.90),
                ('2026-12-15', 'Cebu City', 'DIESEL', null, 77.90, 80.90),
                ('2026-12-15', 'Lapu-Lapu City', 'RON 91', 65.40, 65.40, 68.30)
        """)
        con.execute("""
            create table warehouse.week_over_week (
                week_start date, area_name varchar, product varchar,
                change double, prev_week_start date
            )
        """)
        yield con


def test_headline_uses_current_ranges_instead_of_old_common_prices(warehouse):
    assert warehouse.execute(home_query("headline")).fetchall() == [
        ("RON 91", None, 66.40, 68.90, None, None),
        ("DIESEL", None, 77.90, 80.90, None, None),
    ]


def test_headline_compares_only_the_product_with_a_common_price(warehouse):
    warehouse.execute("""
        update warehouse.common_price set common_price = 80
        where week_start = '2026-12-15' and product = 'DIESEL'
    """)
    warehouse.execute("""
        insert into warehouse.week_over_week values
            ('2026-12-15', 'Cebu City', 'DIESEL', -7, '2026-11-17')
    """)
    assert warehouse.execute(home_query("headline")).fetchall() == [
        ("RON 91", None, 66.40, 68.90, None, None),
        ("DIESEL", 80, 77.90, 80.90, -7, "Nov 17, 2026"),
    ]


def test_missing_city_and_product_never_reuse_old_prices(warehouse):
    warehouse.execute("""
        insert into warehouse.common_price values
            ('2026-12-22', 'Barili', 'RON 95', 70, 70, 70)
    """)
    assert warehouse.execute(home_query("headline")).fetchall() == [
        ("RON 91", None, None, None, None, None),
        ("DIESEL", None, None, None, None, None),
    ]
    assert warehouse.execute(home_query("cheapest")).fetchone() == (None, None)


def test_lowest_ron_91_includes_ranges_and_lists_ties(warehouse):
    warehouse.execute("""
        insert into warehouse.common_price values
            ('2026-11-17', 'Barili', 'RON 91', 60, 60, 62),
            ('2026-12-15', 'Barili', 'RON 91', null, 65.40, 67)
    """)
    assert warehouse.execute(home_query("cheapest")).fetchone() == (65.40, "Barili, Lapu-Lapu City")
