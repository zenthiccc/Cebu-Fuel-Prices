select c.*, d.sort_order as product_order, d.product_group
from marts.fct_weekly_common_price c
join marts.dim_product d using (product)
