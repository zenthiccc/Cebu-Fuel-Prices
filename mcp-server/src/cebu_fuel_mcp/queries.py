"""Read-only queries over the marts. Every value comes from a parameterized SQL query.

These functions know nothing about MCP: they take a DuckDB cursor and return the models
in `models.py`, and raise `InvalidInput` (with a message meant for the model to read) on
arguments that don't match the data.
"""

from __future__ import annotations

import difflib
import re
from datetime import date

import duckdb

from .models import (
    PRODUCTS,
    Area,
    AreaList,
    AreaPrice,
    AreaRanking,
    BrandComparison,
    BrandPrice,
    Coverage,
    FillUpCost,
    HistoryPoint,
    LatestPrices,
    PriceChange,
    PriceChanges,
    PriceExtreme,
    PriceHistory,
    ProductPrices,
    Week,
)

Cursor = duckdb.DuckDBPyConnection

CAVEATS = [
    "Prices are DOE's prevailing prices from a weekly phone survey of selected stations, not every station's price.",
    "Coverage changes week to week: a place, a product or DOE's COMMON price can be missing from a report.",
    "Prices DOE printed as whole pesos may be rounded by up to PHP 0.50.",
    "Reports before 2023-02-21 are mostly scanned images and are not in this data, apart from four weeks in 2019-2021.",
    "Cebu province only. Lapu-Lapu and Mandaue are independent cities that DOE lists under Cebu.",
]


class InvalidInput(ValueError):
    """An argument that doesn't match the data; the message says what would."""


# --- names -----------------------------------------------------------------------------------


def _area_key(name: str) -> str:
    s = name.lower().strip()
    s = re.sub(r"\bsta\.?\s*", "santa ", s)
    s = re.sub(r"\bsto\.?\s*", "santo ", s)
    s = re.sub(r"\b(city|of|municipality)\b", "", s)
    return re.sub(r"[^a-z0-9]", "", s)


def resolve_area(cur: Cursor, name: str) -> str:
    """Map what a user typed ("lapulapu", "Cebu", "Sta. Fe") to the canonical area name."""
    names = [r[0] for r in cur.execute("select area_name from marts.dim_area").fetchall()]
    by_key = {_area_key(n): n for n in names}
    key = _area_key(name)
    if key in by_key:
        return by_key[key]
    close = difflib.get_close_matches(key, by_key, n=3, cutoff=0.6)
    hint = f" Did you mean {', '.join(by_key[k] for k in close)}?" if close else ""
    raise InvalidInput(f"'{name}' is not a place in Cebu province in this data.{hint} Call list_areas for every name.")


def resolve_product(name: str) -> str:
    up = re.sub(r"\s+", " ", name.strip().upper())
    up = re.sub(r"^RON\s*(\d+)$", r"RON \1", up)
    if up in PRODUCTS:
        return up
    raise InvalidInput(f"'{name}' is not a product DOE reports. Use one of: {', '.join(PRODUCTS)}.")


def resolve_brand(cur: Cursor, name: str) -> str:
    rows = cur.execute("select brand_key, brand_name, doe_column_names from marts.dim_brand").fetchall()
    key = re.sub(r"[^a-z0-9]", "", name.lower())
    for brand_key, brand_name, columns in rows:
        aliases = {brand_key, brand_name, *(columns or "").split(" / ")}
        if key in {re.sub(r"[^a-z0-9]", "", a.lower()) for a in aliases if a}:
            return brand_key
    raise InvalidInput(f"'{name}' is not a brand in DOE's report. Use one of: {', '.join(r[1] for r in rows)}.")


def _brand_names(cur: Cursor) -> dict[str, str]:
    return dict(cur.execute("select brand_key, brand_name from marts.dim_brand").fetchall())


# --- weeks -----------------------------------------------------------------------------------


def _week(cur: Cursor, week_start: date) -> Week:
    row = cur.execute(
        "select week_start, week_end, source_url from marts.dim_week where week_start = ?", [week_start]
    ).fetchone()
    assert row is not None, week_start
    return Week(week_start=row[0], week_end=row[1], report_url=row[2])


def latest_parsed_week(cur: Cursor) -> date:
    return cur.execute("select max(week_start) from marts.dim_week where parse_status = 'ok'").fetchone()[0]


def resolve_week(cur: Cursor, day: date) -> date:
    """The parsed report week that contains `day`."""
    row = cur.execute(
        "select week_start, parse_status from marts.dim_week where ? between week_start and week_end "
        "order by week_start desc limit 1",
        [day],
    ).fetchone()
    if row and row[1] == "ok":
        return row[0]
    before, after = cur.execute(
        "select max(week_start) filter (where week_start <= $d), min(week_start) filter (where week_start > $d) "
        "from marts.dim_week where parse_status = 'ok'",
        {"d": day},
    ).fetchone()
    nearest = " or ".join(str(w) for w in (before, after) if w) or "none"
    why = (
        "DOE's report for that week isn't parsed (it is a scan or has no Cebu rows)"
        if row
        else "DOE published no report covering that date"
    )
    raise InvalidInput(f"No prices for the week of {day}: {why}. Nearest weeks with prices: {nearest}.")


def _weeks_behind(cur: Cursor, week_start: date) -> int:
    return cur.execute(
        "select count(*) from marts.dim_week where parse_status = 'ok' and week_start > ?", [week_start]
    ).fetchone()[0]


# --- tools -----------------------------------------------------------------------------------


def list_areas(cur: Cursor, reported_only: bool = True) -> AreaList:
    rows = cur.execute(
        """
        with reported as (
            select area_name, week_start from marts.fct_weekly_common_price
            union
            select area_name, week_start from marts.fct_weekly_price
        )
        select a.area_name, a.psgc_code, a.area_type,
               count(distinct r.week_start), min(r.week_start), max(r.week_start)
        from marts.dim_area a left join reported r using (area_name)
        group by all
        having count(r.week_start) > 0 or not ?
        order by count(distinct r.week_start) desc, a.area_name
        """,
        [reported_only],
    ).fetchall()
    areas = [
        Area(area_name=r[0], psgc_code=r[1], area_type=r[2], weeks_reported=r[3], first_week=r[4], last_week=r[5])
        for r in rows
    ]
    return AreaList(
        areas=areas,
        note="Most-reported first. DOE surveys a changing subset of Cebu's places each "
        "week; places with few weeks have sparse data.",
    )


def latest_prices(cur: Cursor, area: str, product: str | None = None) -> LatestPrices:
    area = resolve_area(cur, area)
    product = resolve_product(product) if product else None
    week = cur.execute(
        """
        select max(week_start) from (
            select week_start, product from marts.fct_weekly_common_price where area_name = ?
            union all
            select week_start, product from marts.fct_weekly_price where area_name = ?
        ) where ? is null or product = ?
        """,
        [area, area, product, product],
    ).fetchone()[0]
    if week is None:
        what = f"{product} prices" if product else "prices"
        raise InvalidInput(f"DOE has never reported {what} for {area} in the parsed reports.")
    return LatestPrices(
        area=area,
        week=_week(cur, week),
        weeks_behind_latest=_weeks_behind(cur, week),
        products=_products_for_week(cur, area, week, product),
    )


def _products_for_week(cur: Cursor, area: str, week: date, product: str | None) -> list[ProductPrices]:
    names = _brand_names(cur)
    summary = {
        r[0]: r[1:]
        for r in cur.execute(
            "select product, common_price, overall_min, overall_max from marts.fct_weekly_common_price "
            "where area_name = ? and week_start = ?",
            [area, week],
        ).fetchall()
    }
    brands: dict[str, list[BrandPrice]] = {}
    for prod, key, pmin, pmax, rounded in cur.execute(
        "select product, brand_key, price_min, price_max, has_whole_peso from marts.fct_weekly_price "
        "where area_name = ? and week_start = ? order by price_mid, brand_key",
        [area, week],
    ).fetchall():
        brands.setdefault(prod, []).append(
            BrandPrice(brand=names.get(key, key), price_min=pmin, price_max=pmax, may_be_rounded=rounded)
        )
    order = cur.execute("select product from marts.dim_product order by sort_order").fetchall()
    out = []
    for (prod,) in order:
        if (product and prod != product) or (prod not in summary and prod not in brands):
            continue
        common, omin, omax = summary.get(prod, (None, None, None))
        out.append(
            ProductPrices(
                product=prod, common_price=common, overall_min=omin, overall_max=omax, brands=brands.get(prod, [])
            )
        )
    return out


def price_history(
    cur: Cursor, area: str, product: str, start: date | None = None, end: date | None = None, brand: str | None = None
) -> PriceHistory:
    area = resolve_area(cur, area)
    product = resolve_product(product)
    if start and end and start > end:
        raise InvalidInput(f"start ({start}) is after end ({end}).")
    lo, hi = start or date.min, end or date.max
    if brand:
        brand_key = resolve_brand(cur, brand)
        rows = cur.execute(
            "select week_start, price_mid, price_min, price_max from marts.fct_weekly_price "
            "where area_name = ? and product = ? and brand_key = ? and week_start between ? and ? "
            "order by week_start",
            [area, product, brand_key, lo, hi],
        ).fetchall()
        points = [HistoryPoint(week_start=w, price=mid, price_min=pmin, price_max=pmax) for w, mid, pmin, pmax in rows]
        brand_name = _brand_names(cur)[brand_key]
        note = f"{brand_name}'s prevailing price; 'price' is the middle of its range."
    else:
        rows = cur.execute(
            "select week_start, common_price, overall_min, overall_max from marts.fct_weekly_common_price "
            "where area_name = ? and product = ? and week_start between ? and ? order by week_start",
            [area, product, lo, hi],
        ).fetchall()
        points = [
            HistoryPoint(
                week_start=w,
                common_price=common,
                price_min=omin,
                price_max=omax,
                price=common if common is not None else _mid(omin, omax),
            )
            for w, common, omin, omax in rows
        ]
        brand_name = None
        note = "'price' is DOE's COMMON price, or the middle of the overall range in weeks without one."
    priced = [p for p in points if p.price is not None]
    first, last = (priced[0], priced[-1]) if priced else (None, None)
    if first and last:
        first = first.model_copy(update={"report_url": _week(cur, first.week_start).report_url})
        last = last.model_copy(update={"report_url": _week(cur, last.week_start).report_url})
    change = round(last.price - first.price, 2) if first and last else None
    return PriceHistory(
        area=area,
        product=product,
        brand=brand_name,
        weeks=len(points),
        first=first,
        last=last,
        lowest=_extreme(cur, priced, min),
        highest=_extreme(cur, priced, max),
        change=change,
        change_pct=round(100 * change / first.price, 2) if change is not None and first.price else None,
        points=points,
        note=note + " Weeks the place or product wasn't reported are left out, so check the dates for gaps.",
    )


def _mid(a: float | None, b: float | None) -> float | None:
    if a is None and b is None:
        return None
    a = b if a is None else a
    b = a if b is None else b
    return round((a + b) / 2, 3)


def _extreme(cur: Cursor, points: list[HistoryPoint], fn) -> PriceExtreme | None:
    if not points:
        return None
    p = fn(points, key=lambda p: p.price)
    return PriceExtreme(week_start=p.week_start, price=p.price, report_url=_week(cur, p.week_start).report_url)


def compare_brands(cur: Cursor, area: str, product: str, week: date | None = None) -> BrandComparison:
    area = resolve_area(cur, area)
    product = resolve_product(product)
    if week is None:
        week_start = cur.execute(
            "select max(week_start) from marts.fct_weekly_price where area_name = ? and product = ?", [area, product]
        ).fetchone()[0]
        if week_start is None:
            raise InvalidInput(f"DOE has never reported brand prices for {product} in {area}.")
    else:
        week_start = resolve_week(cur, week)
    names = _brand_names(cur)
    rows = cur.execute(
        "select brand_key, price_min, price_max, has_whole_peso, price_mid from marts.fct_weekly_price "
        "where area_name = ? and product = ? and week_start = ? order by price_mid, brand_key",
        [area, product, week_start],
    ).fetchall()
    if not rows:
        raise InvalidInput(
            f"The report for the week of {week_start} has no brand prices for {product} in {area}. "
            "Call get_latest_prices to find the last week it was reported."
        )
    brands = [BrandPrice(brand=names.get(k, k), price_min=a, price_max=b, may_be_rounded=r) for k, a, b, r, _ in rows]
    return BrandComparison(
        area=area,
        product=product,
        week=_week(cur, week_start),
        weeks_behind_latest=_weeks_behind(cur, week_start),
        brands=brands,
        cheapest=brands[0].brand,
        priciest=brands[-1].brand,
        spread=round(rows[-1][4] - rows[0][4], 2) if len(rows) > 1 else None,
    )


def rank_areas(
    cur: Cursor, product: str, week: date | None = None, order: str = "cheapest", limit: int = 10
) -> AreaRanking:
    product = resolve_product(product)
    if order not in ("cheapest", "priciest"):
        raise InvalidInput("order must be 'cheapest' or 'priciest'.")
    week_start = (
        resolve_week(cur, week)
        if week
        else cur.execute(
            "select max(week_start) from marts.fct_weekly_common_price where product = ?", [product]
        ).fetchone()[0]
    )
    direction = "asc" if order == "cheapest" else "desc"
    sort_col = "lowest" if order == "cheapest" else "highest"
    rows = cur.execute(
        f"""
        with brand as (
            select area_name, min(price_min) as bmin, max(price_max) as bmax
            from marts.fct_weekly_price where product = $product and week_start = $week group by 1
        ),
        summary as (
            select area_name, common_price, overall_min, overall_max
            from marts.fct_weekly_common_price where product = $product and week_start = $week
        )
        select area_name,
               coalesce(s.overall_min, b.bmin, s.overall_max) as lowest,
               coalesce(s.overall_max, b.bmax, s.overall_min) as highest,
               s.common_price
        from summary s full join brand b using (area_name)
        where coalesce(s.overall_min, b.bmin, s.overall_max) is not null
        order by {sort_col} {direction}, area_name
        """,  # direction and sort_col come from the two fixed choices above, never from input
        {"product": product, "week": week_start},
    ).fetchall()
    areas = [
        AreaPrice(rank=i, area=a, lowest_price=lo, highest_price=hi, common_price=c)
        for i, (a, lo, hi, c) in enumerate(rows[:limit], start=1)
    ]
    return AreaRanking(
        product=product,
        week=_week(cur, week_start),
        order=order,
        areas=areas,
        areas_reported=len(rows),
        note="Ranked by the lowest price DOE found in each place (highest for 'priciest'). Places missing from "
        "this week's report aren't ranked.",
    )


def fill_up_cost(cur: Cursor, product: str, liters: float, area: str = "Cebu City") -> FillUpCost:
    if not 0 < liters <= 10_000:
        raise InvalidInput("liters must be more than 0 and at most 10000.")
    latest = latest_prices(cur, area, product)
    p = latest.products[0]
    candidates = [x for x in (p.overall_min, p.overall_max, p.common_price) if x is not None]
    candidates += [v for b in p.brands for v in (b.price_min, b.price_max)]
    low, high = min(candidates), max(candidates)
    typical = p.common_price
    return FillUpCost(
        area=latest.area,
        product=p.product,
        liters=liters,
        week=latest.week,
        weeks_behind_latest=latest.weeks_behind_latest,
        price_low=low,
        price_high=high,
        price_typical=typical,
        cost_low=round(low * liters, 2),
        cost_high=round(high * liters, 2),
        cost_typical=round(typical * liters, 2) if typical is not None else None,
        note="Low and high span every price DOE found for this product here in that week. Pump prices change "
        "during the week, so treat this as an estimate.",
    )


def weekly_changes(cur: Cursor, product: str | None = None, area: str | None = None, limit: int = 20) -> PriceChanges:
    product = resolve_product(product) if product else None
    area = resolve_area(cur, area) if area else None
    where = "(? is null or product = ?) and (? is null or area_name = ?)"
    params = [product, product, area, area]
    week_start = cur.execute(f"select max(week_start) from marts.fct_week_over_week where {where}", params).fetchone()[
        0
    ]
    if week_start is None:
        return PriceChanges(week=None, changes=[], note="No week-over-week COMMON price changes match.")
    rows = cur.execute(
        f"""
        select area_name, product, week_start, common_price, prev_week_start, prev_common_price, change, change_pct
        from marts.fct_week_over_week where {where} and week_start = ?
        order by abs(change) desc, area_name, product limit ?
        """,
        [*params, week_start, limit],
    ).fetchall()
    changes = [
        PriceChange(
            area=r[0],
            product=r[1],
            week_start=r[2],
            common_price=r[3],
            prev_week_start=r[4],
            prev_common_price=r[5],
            change=r[6],
            change_pct=r[7],
        )
        for r in rows
    ]
    return PriceChanges(
        week=_week(cur, week_start),
        changes=changes,
        note="Changes in DOE's COMMON price since the previous report that had one for the same place and "
        "product; check prev_week_start, which can be more than a week earlier.",
    )


def coverage(cur: Cursor, origin: str, checked_at, stale: bool) -> Coverage:
    counts = dict(cur.execute("select parse_status, count(*) from marts.dim_week group by 1").fetchall())
    first_pub, latest_pub = cur.execute("select min(week_start), max(week_start) from marts.dim_week").fetchone()
    first_parsed = cur.execute("select min(week_start) from marts.dim_week where parse_status = 'ok'").fetchone()[0]
    # Continuous coverage: from the first parsed week after which no two published weeks in a row are unparsed.
    weeks = cur.execute("select week_start, parse_status from marts.dim_week order by week_start").fetchall()
    since = None
    for i in range(len(weeks) - 1, -1, -1):
        if weeks[i][1] != "ok" and i > 0 and weeks[i - 1][1] != "ok":
            break
        if weeks[i][1] == "ok":
            since = weeks[i][0]
    gaps = [w for w, s in weeks if since and w > since and s != "ok"]
    latest = latest_parsed_week(cur)
    seen = cur.execute("select max(first_seen_at) from marts.dim_week").fetchone()[0]
    return Coverage(
        reports_published=sum(counts.values()),
        reports_parsed=counts.get("ok", 0),
        reports_failed=counts.get("failed", 0),
        reports_without_cebu=counts.get("no_cebu", 0),
        first_published_week=first_pub,
        first_parsed_week=first_parsed,
        continuous_since=since,
        weeks_missing_since_then=gaps,
        latest_published_week=latest_pub,
        latest_parsed=_week(cur, latest),
        newest_report_seen_at=seen,
        data_origin=origin,
        data_checked_at=checked_at,
        data_is_stale=stale,
        caveats=CAVEATS,
    )
