from datetime import date

import pytest

from cebu_fuel_mcp import queries
from cebu_fuel_mcp.queries import InvalidInput

from .conftest import W3, W5, W6


@pytest.mark.parametrize(
    "typed, canonical",
    [
        ("Cebu", "Cebu City"),
        ("cebu city", "Cebu City"),
        ("CEBU CITY", "Cebu City"),
        ("lapulapu", "Lapu-Lapu City"),
        ("Lapu Lapu", "Lapu-Lapu City"),
        ("Mandaue", "Mandaue City"),
        ("Sta. Fe", "Santa Fe"),
        ("Sta Fe", "Santa Fe"),
    ],
)
def test_resolve_area_accepts_common_spellings(cur, typed, canonical):
    assert queries.resolve_area(cur, typed) == canonical


def test_resolve_area_suggests_close_names(cur):
    with pytest.raises(InvalidInput, match="Did you mean Mandaue City"):
        queries.resolve_area(cur, "Mandau")


def test_resolve_area_rejects_places_outside_cebu(cur):
    with pytest.raises(InvalidInput, match="not a place in Cebu"):
        queries.resolve_area(cur, "Quezon City")


@pytest.mark.parametrize("typed", ["diesel", "ron91", "RON  91", "ron 91"])
def test_resolve_product_normalizes(typed):
    assert queries.resolve_product(typed) in {"DIESEL", "RON 91"}


def test_resolve_product_lists_choices():
    with pytest.raises(InvalidInput, match="RON 100, RON 97"):
        queries.resolve_product("unleaded")


@pytest.mark.parametrize(
    "typed, key", [("petron", "PETRON"), ("Jetti", "PTT_JETTI"), ("PTT", "PTT_JETTI"), ("PTT / Jetti", "PTT_JETTI")]
)
def test_resolve_brand(cur, typed, key):
    assert queries.resolve_brand(cur, typed) == key


def test_list_areas_reported_only(cur):
    result = queries.list_areas(cur)
    names = [a.area_name for a in result.areas]
    assert names[0] == "Cebu City"  # most weeks first
    assert "Alcoy" not in names
    cebu = result.areas[0]
    assert (cebu.weeks_reported, cebu.first_week, cebu.last_week) == (3, W3, W6)


def test_list_areas_all(cur):
    assert "Alcoy" in [a.area_name for a in queries.list_areas(cur, reported_only=False).areas]


def test_latest_prices_newest_week(cur):
    result = queries.latest_prices(cur, "Cebu City")
    assert result.week.week_start == W6
    assert result.week.week_end == date(2025, 2, 17)
    assert result.week.report_url == "https://doe.example/2025-02-11.pdf"
    assert result.weeks_behind_latest == 0
    assert [p.product for p in result.products] == ["RON 91", "DIESEL"]  # DOE's order
    diesel = result.products[1]
    assert (diesel.common_price, diesel.overall_min, diesel.overall_max) == (62.0, 60.0, 64.0)
    assert [b.brand for b in diesel.brands] == ["Independent", "Caltex", "Petron", "Shell"]  # cheapest first
    assert [b.may_be_rounded for b in diesel.brands] == [False, True, False, False]


def test_latest_prices_for_a_place_missing_from_the_newest_report(cur):
    result = queries.latest_prices(cur, "Mandaue", "DIESEL")
    assert result.week.week_start == W5
    assert result.weeks_behind_latest == 1


def test_latest_prices_never_reported(cur):
    with pytest.raises(InvalidInput, match="never reported"):
        queries.latest_prices(cur, "Alcoy")
    with pytest.raises(InvalidInput, match="never reported KEROSENE"):
        queries.latest_prices(cur, "Cebu City", "KEROSENE")


def test_price_history_uses_common_then_overall_midpoint(cur):
    result = queries.price_history(cur, "Cebu City", "DIESEL")
    assert [(p.week_start, p.price) for p in result.points] == [(W3, 60.0), (W5, 62.0), (W6, 62.0)]
    assert result.points[1].common_price is None
    assert result.change == 2.0
    assert result.change_pct == 3.33
    assert (result.lowest.week_start, result.lowest.price) == (W3, 60.0)
    assert result.highest.price == 62.0
    assert result.brand is None


def test_price_history_for_one_brand(cur):
    result = queries.price_history(cur, "Cebu City", "DIESEL", brand="petron")
    assert result.brand == "Petron"
    assert [p.price for p in result.points] == [64.0, 65.0, 63.5]
    assert result.change == -0.5


def test_price_history_date_window(cur):
    result = queries.price_history(cur, "Cebu City", "DIESEL", start=W5, end=W5)
    assert [p.week_start for p in result.points] == [W5]


def test_price_history_rejects_reversed_window(cur):
    with pytest.raises(InvalidInput, match="after end"):
        queries.price_history(cur, "Cebu City", "DIESEL", start=W6, end=W3)


def test_price_history_empty_window(cur):
    result = queries.price_history(cur, "Cebu City", "DIESEL", start=date(2030, 1, 1))
    assert result.weeks == 0
    assert result.first is None and result.change is None


def test_compare_brands_latest(cur):
    result = queries.compare_brands(cur, "Cebu City", "DIESEL")
    assert result.week.week_start == W6
    assert (result.cheapest, result.priciest, result.spread) == ("Independent", "Shell", 3.75)


def test_compare_brands_for_a_date_inside_a_week(cur):
    result = queries.compare_brands(cur, "Cebu City", "DIESEL", date(2025, 2, 6))  # a Thursday in W5
    assert result.week.week_start == W5
    assert result.weeks_behind_latest == 1
    assert result.spread is None  # one brand


def test_compare_brands_unparsed_week_points_to_neighbours(cur):
    with pytest.raises(InvalidInput, match=r"isn't parsed.*2025-01-21 or 2025-02-04"):
        queries.compare_brands(cur, "Cebu City", "DIESEL", date(2025, 1, 30))


def test_compare_brands_week_without_that_place(cur):
    with pytest.raises(InvalidInput, match="no brand prices"):
        queries.compare_brands(cur, "Mandaue", "DIESEL", W6)


def test_rank_areas_cheapest_and_priciest(cur):
    cheap = queries.rank_areas(cur, "DIESEL")
    assert cheap.week.week_start == W6
    assert [(a.rank, a.area, a.lowest_price) for a in cheap.areas] == [
        (1, "Lapu-Lapu City", 59.5),
        (2, "Cebu City", 60.0),
    ]
    assert cheap.areas_reported == 2
    dear = queries.rank_areas(cur, "DIESEL", order="priciest", limit=1)
    assert [(a.area, a.highest_price) for a in dear.areas] == [("Cebu City", 64.0)]
    assert dear.areas_reported == 2


def test_rank_areas_rejects_bad_order(cur):
    with pytest.raises(InvalidInput):
        queries.rank_areas(cur, "DIESEL", order="random")


def test_fill_up_cost(cur):
    result = queries.fill_up_cost(cur, "DIESEL", 40)
    assert (result.price_low, result.price_high, result.price_typical) == (60.0, 64.0, 62.0)
    assert (result.cost_low, result.cost_high, result.cost_typical) == (2400.0, 2560.0, 2480.0)
    assert result.area == "Cebu City"


def test_fill_up_cost_without_common_price(cur):
    result = queries.fill_up_cost(cur, "DIESEL", 10, "Lapu-Lapu")
    assert result.price_typical is None and result.cost_typical is None
    assert (result.cost_low, result.cost_high) == (595.0, 610.0)


@pytest.mark.parametrize("liters", [0, -5, 20_000])
def test_fill_up_cost_rejects_bad_liters(cur, liters):
    with pytest.raises(InvalidInput):
        queries.fill_up_cost(cur, "DIESEL", liters)


def test_weekly_changes_latest_week(cur):
    result = queries.weekly_changes(cur)
    assert result.week.week_start == W6
    assert [(c.area, c.change, c.prev_week_start) for c in result.changes] == [("Cebu City", 2.0, W3)]


def test_weekly_changes_for_a_place_uses_its_own_latest_week(cur):
    result = queries.weekly_changes(cur, area="Mandaue")
    assert result.week.week_start == W5


def test_weekly_changes_none(cur):
    result = queries.weekly_changes(cur, product="KEROSENE")
    assert result.week is None and result.changes == []


def test_coverage(cur):
    result = queries.coverage(cur, "local file", None, False)
    assert (result.reports_published, result.reports_parsed, result.reports_failed) == (7, 4, 3)
    assert result.first_parsed_week == date(2024, 6, 4)
    assert result.continuous_since == W3
    assert result.weeks_missing_since_then == [date(2025, 1, 28)]
    assert result.latest_parsed.week_start == W6
    assert result.caveats == queries.CAVEATS


def test_price_history_cites_reports_for_the_summary_points(cur):
    result = queries.price_history(cur, "Cebu City", "DIESEL")
    assert result.first.report_url == "https://doe.example/2025-01-21.pdf"
    assert result.last.report_url == "https://doe.example/2025-02-11.pdf"
    assert result.lowest.report_url == "https://doe.example/2025-01-21.pdf"
    assert all(p.report_url is None for p in result.points)  # kept out of the series to keep results small
