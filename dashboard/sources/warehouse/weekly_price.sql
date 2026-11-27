select p.*, b.brand_name, a.lgu_name, a.area_type, d.sort_order as product_order, d.product_group
from marts.fct_weekly_price p
join marts.dim_brand b using (brand_key)
join marts.dim_area a using (area_name)
join marts.dim_product d using (product)
