-- DOE's own summary of each row: the COMMON price and the OVERALL range.
with cells as (
    select * from {{ ref('int_price_cells_valid') }} where cell_type in ('common', 'overall')
),

keys as (
    select distinct week_start, area, psgc_code, product from cells
)

select
    k.week_start,
    k.area as area_name,
    k.psgc_code,
    k.product,
    c.price_min as common_price,
    o.price_min as overall_min,
    o.price_max as overall_max
from keys k
left join cells c on c.cell_type = 'common' and (c.week_start, c.area, c.product) = (k.week_start, k.area, k.product)
left join cells o on o.cell_type = 'overall' and (o.week_start, o.area, o.product) = (k.week_start, k.area, k.product)
