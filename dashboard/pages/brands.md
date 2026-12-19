---
title: Cebu fuel prices by brand
description: Compare fuel brands in Cebu by city and fuel type. See how the gap between the cheapest and priciest brands changes each week.
---

How much the brand you pick matters: the gap between the cheapest and the most expensive brand DOE found, per place and product. A brand's price is the middle of the range DOE reported for it.

```sql areas
select distinct area_name from warehouse.weekly_price order by 1
```

```sql products
select distinct product, product_order from warehouse.weekly_price order by product_order
```

<Dropdown data={areas} name=area value=area_name defaultValue="Cebu City" title="City / municipality" />
<Dropdown data={products} name=product value=product defaultValue="RON 91" title="Product" />

```sql latest_brands
select brand_name, price_min, price_max, price_mid
from warehouse.weekly_price
where area_name = '${inputs.area.value}'
  and product = '${inputs.product.value}'
  and week_start = (select max(week_start) from warehouse.weekly_price where area_name = '${inputs.area.value}' and product = '${inputs.product.value}')
order by price_mid
```

<BarChart data={latest_brands} x=brand_name y=price_mid swapXY=true sort=false yFmt='"₱"0.00' title="Latest report: price by brand" />

```sql spread_history
select week_start, spread, cheapest_brand_name, priciest_brand_name, n_brands
from warehouse.brand_spread
where area_name = '${inputs.area.value}' and product = '${inputs.product.value}' and week_start >= '2023-02-21'
order by week_start
```

<LineChart data={spread_history} x=week_start y=spread yFmt='"₱"0.00' yAxisTitle="₱ per liter" title="Most expensive minus cheapest brand" />

## Where the spread is widest

Average gap over the last 12 reports, per place, for the product above.

```sql widest
select
    area_name as "City / municipality",
    avg(spread) as "average spread",
    avg(n_brands) as "brands seen",
    mode(cheapest_brand_name) as "usually cheapest",
    mode(priciest_brand_name) as "usually priciest"
from warehouse.brand_spread
where product = '${inputs.product.value}'
  and week_start in (select distinct week_start from warehouse.brand_spread order by week_start desc limit 12)
group by 1
order by 2 desc
```

<DataTable data={widest} rows=all>
  <Column id="City / municipality" />
  <Column id="average spread" fmt='"₱"0.00' />
  <Column id="brands seen" fmt='0.0' />
  <Column id="usually cheapest" />
  <Column id="usually priciest" />
</DataTable>
