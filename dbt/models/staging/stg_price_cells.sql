-- Parsed Cebu cells with week, canonical names and quality flags. Nothing is dropped here.
with cells as (
    select * from {{ source('raw', 'price_cells') }}
),

files as (
    select file_id, week_start, week_end from {{ ref('stg_files') }} where parse_status = 'ok'
)

select
    c.file_id,
    f.week_start,
    f.week_end,
    c.page,
    c.province,
    c.lgu as lgu_label,
    c.area,
    c.psgc_code,
    c.product,
    case when c.brand in ('OVERALL', 'COMMON') then lower(c.brand) else 'brand' end as cell_type,
    c.brand as column_name,
    b.brand_key,
    c.raw_text,
    c.price_min,
    c.price_max,
    -- A whole-peso value may be Excel's rounding of a narrow cell (PLAN.md: Cells).
    regexp_matches(c.raw_text, '(^|[^0-9.])[0-9]+($|[^0-9.])') as has_whole_peso,
    (c.price_min is not null and c.price_min not between {{ var('price_floor') }} and {{ var('price_ceiling') }})
        or (c.price_max is not null and c.price_max not between {{ var('price_floor') }} and {{ var('price_ceiling') }})
        as is_out_of_range,
    coalesce(c.price_min > c.price_max, false) as is_inverted
from cells c
join files f using (file_id)
left join {{ ref('brands') }} b on b.brand = c.brand
