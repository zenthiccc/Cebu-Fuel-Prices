---
title: Cebu fuel cost calculator
description: Estimate your fill-up cost in Philippine pesos. Choose a Cebu city or municipality, fuel type and number of liters to compare costs across brands.
---

Estimate a fill-up by brand using the latest available prices for your location and fuel.

```sql areas
select distinct area_name from warehouse.weekly_price order by 1
```

```sql products
select distinct product, product_order from warehouse.weekly_price order by product_order
```

<Dropdown data={areas} name=area value=area_name defaultValue="Cebu City" title="City / municipality" />
<Dropdown data={products} name=product value=product defaultValue="RON 91" title="Product" />
<Slider name=liters title="Liters" min=1 max=80 step=1 defaultValue=40 />

```sql cost
select
    brand_name as brand,
    price_min * ${inputs.liters} as low,
    price_max * ${inputs.liters} as high,
    price_mid * ${inputs.liters} as typical,
    price_min,
    price_max,
    strftime(week_start, '%B %-d, %Y') as week
from warehouse.weekly_price
where area_name = '${inputs.area.value}'
  and product = '${inputs.product.value}'
  and week_start = (select max(week_start) from warehouse.weekly_price where area_name = '${inputs.area.value}' and product = '${inputs.product.value}')
order by typical
```

{#if cost.length > 0}

<BigValue data={cost} value=typical fmt='"₱"#,##0' title="Cheapest brand, typical price" />
<BigValue data={cost.slice(-1)} value=typical fmt='"₱"#,##0' title="Priciest brand, typical price" />

<DataTable data={cost} rows=all>
  <Column id=brand />
  <Column id=low title="Lowest seen" fmt='"₱"#,##0.00' />
  <Column id=typical title="Typical" fmt='"₱"#,##0.00' />
  <Column id=high title="Highest seen" fmt='"₱"#,##0.00' />
  <Column id=price_min title="₱/L low" fmt='0.00' />
  <Column id=price_max title="₱/L high" fmt='0.00' />
</DataTable>

Prices from the report for the week of {cost[0].week}. "Typical" uses the middle of the range DOE reported for each brand.

{:else}

DOE reported no brand prices for {inputs.product.value} in {inputs.area.value} in the latest report that had any. Try another product or place.

{/if}
