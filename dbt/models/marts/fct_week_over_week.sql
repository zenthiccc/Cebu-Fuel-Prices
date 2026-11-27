-- Change in DOE's COMMON price per area and product since the previous report that had one.
with prices as (
    select week_start, area_name, psgc_code, product, common_price
    from {{ ref('fct_weekly_common_price') }}
    where common_price is not null
),

lagged as (
    select
        *,
        lag(week_start) over w as prev_week_start,
        lag(common_price) over w as prev_common_price
    from prices
    window w as (partition by area_name, product order by week_start)
)

select
    week_start,
    area_name,
    psgc_code,
    product,
    common_price,
    prev_week_start,
    prev_common_price,
    date_diff('day', prev_week_start, week_start) // 7 as weeks_since_prev,
    round(common_price - prev_common_price, 2) as change,
    round(100 * (common_price - prev_common_price) / prev_common_price, 2) as change_pct
from lagged
where prev_week_start is not null
