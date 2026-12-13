from pathlib import Path

import duckdb


def test_headline_dates_follow_each_products_latest_common_price():
    page = (Path(__file__).parents[1] / "dashboard/pages/index.md").read_text()
    query = page.split("```sql headline\n", 1)[1].split("```", 1)[0]
    with duckdb.connect() as con:
        con.execute("create schema warehouse")
        con.execute("""
            create table warehouse.common_price as
            select 'Cebu City' as area_name, * from (values
                (date '2026-11-03', 'RON 91', 85.30),
                (date '2026-11-03', 'DIESEL', 93.50),
                (date '2026-11-10', 'RON 91', null),
                (date '2026-11-10', 'DIESEL', 90.80)
            ) prices(week_start, product, common_price)
        """)
        con.execute("""
            create table warehouse.week_over_week as
            select 'Cebu City' as area_name, date '2026-11-10' as week_start,
                   'DIESEL' as product, -2.70 as change
        """)
        labels = {row[0]: row[-1] for row in con.execute(query).fetchall()}
        assert labels == {"RON 91": "November 3, 2026", "DIESEL": "November 10, 2026"}
