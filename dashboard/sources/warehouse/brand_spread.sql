select s.*, cb.brand_name as cheapest_brand_name, pb.brand_name as priciest_brand_name
from marts.fct_brand_spread s
join marts.dim_brand cb on cb.brand_key = s.cheapest_brand
join marts.dim_brand pb on pb.brand_key = s.priciest_brand
