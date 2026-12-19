---
title: Cebu fuel price history
description: Track weekly gasoline, diesel and kerosene prices by city or municipality in Cebu using Department of Energy reports since February 2023.
---

```sql areas
select distinct area_name from warehouse.common_price order by 1
```

<Dropdown data={areas} name=area value=area_name defaultValue="Cebu City" title="City / municipality" />

<ButtonGroup name=group>
  <ButtonGroupItem valueLabel="Gasoline" value="gasoline" default />
  <ButtonGroupItem valueLabel="Diesel" value="diesel" />
  <ButtonGroupItem valueLabel="Kerosene" value="kerosene" />
</ButtonGroup>

```sql history
select week_start, product, common_price
from warehouse.common_price
where area_name = '${inputs.area.value}'
  and product_group = '${inputs.group}'
  and common_price is not null
  and week_start >= '2023-02-21'
order by week_start, product_order
```

<LineChart
  data={history}
  x=week_start
  y=common_price
  series=product
  yFmt='"₱"0'
  yAxisTitle="Common price, ₱ per liter"
  title="DOE common price, {inputs.area.value}"
/>

Weekly series since February 21, 2023. Earlier reports are scanned images and aren't parsed (see [Data quality](/data-quality)).

```sql change_since
with s as (
    select product, week_start, common_price,
           row_number() over (partition by product order by week_start) as first_n,
           row_number() over (partition by product order by week_start desc) as last_n
    from warehouse.common_price
    where area_name = '${inputs.area.value}' and common_price is not null and week_start >= '2023-02-21'
)
select
    f.product,
    strftime(f.week_start, '%b %Y') as "first report",
    f.common_price as "then",
    strftime(l.week_start, '%b %Y') as "latest report",
    l.common_price as "latest",
    l.common_price - f.common_price as "change"
from s f join s l on l.product = f.product and l.last_n = 1
where f.first_n = 1
order by f.product
```

## Change since the first parsed report

Each product's first and latest report with a DOE common price for this place. DOE doesn't give one every week, so "latest" can be months old for the less common grades.

<DataTable data={change_since}>
  <Column id=product />
  <Column id="first report" />
  <Column id="then" fmt='"₱"0.00' />
  <Column id="latest report" />
  <Column id="latest" fmt='"₱"0.00' />
  <Column id="change" fmt='"₱"0.00' contentType=delta downIsGood=true />
</DataTable>
