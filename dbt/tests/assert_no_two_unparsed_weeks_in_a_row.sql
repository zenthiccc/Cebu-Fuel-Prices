-- PLAN.md: "No more than one week is missing from the weekly series."
-- Since parsing became possible (var continuous_since), two reports in a row that
-- DOE published but we couldn't parse fail the build. Weeks DOE never published
-- (two in May 2025) are a source gap, shown on the data-quality page, not a failure.
with weeks as (
    select week_start, parse_status = 'ok' as parsed
    from {{ ref('dim_week') }}
    where week_start >= date '{{ var("continuous_since") }}'
      and parse_status <> 'no_cebu'  -- the Bohol-only supplements aren't weeks of the series
),

ordered as (
    select *, lag(parsed) over (order by week_start) as prev_parsed
    from weeks
)

select week_start
from ordered
where not parsed and prev_parsed = false
