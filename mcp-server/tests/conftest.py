"""A small, hand-made copy of the marts, so every expected number in the tests can be checked by eye.

Weeks (W = week_start):
  2024-06-04 ok        only Santa Fe RON 91
  2025-01-07 failed    scan
  2025-01-14 failed    scan       (two unparsed in a row: continuous coverage starts after this)
  2025-01-21 ok  W3
  2025-01-28 failed    one-week gap
  2025-02-04 ok  W5
  2025-02-11 ok  W6    newest report; Mandaue City missing from it
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pytest

from cebu_fuel_mcp.data import DataStore
from cebu_fuel_mcp.server import build_server

W3, W5, W6 = date(2025, 1, 21), date(2025, 2, 4), date(2025, 2, 11)

SQL = """
create schema marts;

create table marts.dim_area as select * from (values
    ('Cebu City', '0730600000', 'Cebu City', 'city', true),
    ('Mandaue City', '0731300000', 'Mandaue City', 'city', true),
    ('Lapu-Lapu City', '0731100000', 'Lapu-Lapu City', 'city', true),
    ('Santa Fe', '0702244000', 'Santa Fe', 'municipality', false),
    ('Alcoy', '0702202000', 'Alcoy', 'municipality', false)
) t(area_name, psgc_code, lgu_name, area_type, is_huc);

create table marts.dim_brand as select * from (values
    ('PETRON', 'Petron', 'PETRON', null),
    ('SHELL', 'Shell', 'SHELL', null),
    ('CALTEX', 'Caltex', 'CALTEX', null),
    ('SEAOIL', 'Seaoil', 'SEAOIL', null),
    ('INDEPENDENT', 'Independent', 'INDEPENDENT', 'stations of no listed brand'),
    ('PTT_JETTI', 'PTT / Jetti', 'JETTI / PTT', 'one series')
) t(brand_key, brand_name, doe_column_names, note);

create table marts.dim_product as select * from (values
    ('RON 100', 'gasoline', 1), ('RON 97', 'gasoline', 2), ('RON 95', 'gasoline', 3), ('RON 91', 'gasoline', 4),
    ('DIESEL', 'diesel', 5), ('DIESEL PLUS', 'diesel', 6), ('KEROSENE', 'kerosene', 7)
) t(product, product_group, sort_order);

create table marts.dim_week as select
    week_start::date as week_start, (week_start::date + 6) as week_end, index_label, parse_status,
    parse_note, 'lgu' as layout_family, cebu_cells, file_id,
    'https://doe.example/' || week_start || '.pdf' as source_url,
    first_seen_at::timestamptz as first_seen_at
from (values
    ('2024-06-04', 'June 4 to 10', 'ok', 'period', 1, 'f0', '2024-06-08 10:00:00+08'),
    ('2025-01-07', 'January 7 to 13', 'failed', 'scanned page', 0, 'f1', '2025-01-10 10:00:00+08'),
    ('2025-01-14', 'January 14 to 20', 'failed', 'scanned page', 0, 'f2', '2025-01-17 10:00:00+08'),
    ('2025-01-21', 'January 21 to 27', 'ok', 'period', 10, 'f3', '2025-01-24 10:00:00+08'),
    ('2025-01-28', 'January 28 to February 3', 'failed', 'scanned page', 0, 'f4', '2025-01-31 10:00:00+08'),
    ('2025-02-04', 'February 4 to 10', 'ok', 'period', 10, 'f5', '2025-02-07 10:00:00+08'),
    ('2025-02-11', 'February 11 to 17', 'ok', 'period', 10, 'f6', '2025-02-14 10:00:00+08')
) t(week_start, index_label, parse_status, parse_note, cebu_cells, file_id, first_seen_at);

create table marts.fct_weekly_common_price as select
    week_start::date as week_start, area_name, psgc_code, product,
    common_price::double as common_price, overall_min::double as overall_min, overall_max::double as overall_max
from (values
    ('2025-01-21', 'Cebu City', '0730600000', 'DIESEL', 60.0, 55.0, 65.0),
    ('2025-02-04', 'Cebu City', '0730600000', 'DIESEL', null, 58.0, 66.0),
    ('2025-02-11', 'Cebu City', '0730600000', 'DIESEL', 62.0, 60.0, 64.0),
    ('2025-02-11', 'Cebu City', '0730600000', 'RON 91', 70.0, 68.0, 72.0),
    ('2025-01-21', 'Mandaue City', '0731300000', 'DIESEL', 61.0, 60.0, 62.0),
    ('2025-02-04', 'Mandaue City', '0731300000', 'DIESEL', 63.0, 62.0, 64.0),
    ('2025-02-11', 'Lapu-Lapu City', '0731100000', 'DIESEL', null, 59.5, 61.0),
    ('2024-06-04', 'Santa Fe', '0702244000', 'RON 91', 50.0, 50.0, 50.0)
) t(week_start, area_name, psgc_code, product, common_price, overall_min, overall_max);

create table marts.fct_weekly_price as select
    week_start::date as week_start, area_name, psgc_code, product, brand_key,
    price_min::double as price_min, price_max::double as price_max,
    ((price_min + price_max) / 2)::double as price_mid, has_whole_peso,
    raw_text, 'f' as file_id
from (values
    ('2025-01-21', 'Cebu City', '0730600000', 'DIESEL', 'PETRON', 64.0, 64.0, false, '64.00'),
    ('2025-02-04', 'Cebu City', '0730600000', 'DIESEL', 'PETRON', 65.0, 65.0, false, '65.00'),
    ('2025-02-11', 'Cebu City', '0730600000', 'DIESEL', 'PETRON', 63.0, 64.0, false, '63 - 64'),
    ('2025-02-11', 'Cebu City', '0730600000', 'DIESEL', 'SHELL', 64.0, 64.0, false, '64.00'),
    ('2025-02-11', 'Cebu City', '0730600000', 'DIESEL', 'INDEPENDENT', 60.0, 60.5, false, '60 - 60.5'),
    ('2025-02-11', 'Cebu City', '0730600000', 'DIESEL', 'CALTEX', 61.0, 61.0, true, '61'),
    ('2025-02-04', 'Mandaue City', '0731300000', 'DIESEL', 'PETRON', 63.0, 63.0, false, '63.00'),
    ('2025-02-04', 'Mandaue City', '0731300000', 'DIESEL', 'SHELL', 64.0, 64.0, false, '64.00'),
    ('2025-02-11', 'Lapu-Lapu City', '0731100000', 'DIESEL', 'SEAOIL', 59.5, 59.5, false, '59.50')
) t(week_start, area_name, psgc_code, product, brand_key, price_min, price_max, has_whole_peso, raw_text);

create table marts.fct_week_over_week as select
    week_start::date as week_start, area_name, psgc_code, product, common_price::double as common_price,
    prev_week_start::date as prev_week_start, prev_common_price::double as prev_common_price,
    weeks_since_prev, change::double as change, change_pct::double as change_pct
from (values
    ('2025-02-11', 'Cebu City', '0730600000', 'DIESEL', 62.0, '2025-01-21', 60.0, 3, 2.0, 3.33),
    ('2025-02-04', 'Mandaue City', '0731300000', 'DIESEL', 63.0, '2025-01-21', 61.0, 2, 2.0, 3.28)
) t(week_start, area_name, psgc_code, product, common_price, prev_week_start, prev_common_price,
    weeks_since_prev, change, change_pct);
"""


def make_db(path: Path) -> Path:
    con = duckdb.connect(str(path))
    try:
        con.execute(SQL)
    finally:
        con.close()
    return path


@pytest.fixture(scope="session")
def db_path(tmp_path_factory) -> Path:
    return make_db(tmp_path_factory.mktemp("data") / "fixture.duckdb")


@pytest.fixture
def store(db_path):
    s = DataStore(db_path=db_path)
    yield s
    s.close()


@pytest.fixture
def cur(store):
    c = store.cursor()
    yield c
    c.close()


@pytest.fixture
def server(store):
    return build_server(store)
