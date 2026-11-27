-- Cheapest vs most expensive brand per week, area and product (by the middle of each brand's range).
with p as (
    select week_start, area_name, psgc_code, product, brand_key, price_mid
    from {{ ref('fct_weekly_price') }}
)

select
    week_start,
    area_name,
    psgc_code,
    product,
    count(*) as n_brands,
    arg_min(brand_key, price_mid) as cheapest_brand,
    min(price_mid) as cheapest_price,
    arg_max(brand_key, price_mid) as priciest_brand,
    max(price_mid) as priciest_price,
    round(max(price_mid) - min(price_mid), 2) as spread
from p
group by all
having count(*) >= 2
