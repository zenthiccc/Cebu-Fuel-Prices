-- Prevailing price range per week, area, product and brand (pesos per liter).
select
    week_start,
    area as area_name,
    psgc_code,
    product,
    brand_key,
    price_min,
    price_max,
    (coalesce(price_min, price_max) + coalesce(price_max, price_min)) / 2 as price_mid,
    has_whole_peso,
    raw_text,
    file_id
from {{ ref('int_price_cells_valid') }}
where cell_type = 'brand'
