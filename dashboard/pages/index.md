---
title: Cebu fuel prices
---

```sql latest
select max(week_start) as week_start, strftime(max(week_start), '%B %-d, %Y') as week_label
from warehouse.common_price
```

Prevailing pump prices in Cebu, by city and municipality, from the Department of Energy's weekly Visayas price monitoring.
Latest report: the week of **<Value data={latest} column=week_label />**. Prices are pesos per liter.

```sql headline
select w.product, w.common_price, w.change, w.prev_week_start
from warehouse.week_over_week w
where w.area_name = 'Cebu City'
  and w.week_start = (select max(week_start) from warehouse.common_price)
order by case w.product when 'RON 91' then 1 when 'RON 95' then 2 when 'DIESEL' then 3 else 9 end
```

```sql cheapest
select area_name, common_price
from warehouse.common_price
where product = 'RON 91' and common_price is not null
  and week_start = (select max(week_start) from warehouse.common_price)
order by common_price
limit 1
```

<Grid cols=3>
<BigValue data={headline.where(`product = 'RON 91'`)} value=common_price fmt='"₱"0.00' comparison=change comparisonFmt='"₱"0.00' comparisonTitle="vs last report with a common price" title="Cebu City · RON 91" downIsGood=true />
<BigValue data={headline.where(`product = 'DIESEL'`)} value=common_price fmt='"₱"0.00' comparison=change comparisonFmt='"₱"0.00' comparisonTitle="vs last report with a common price" title="Cebu City · Diesel" downIsGood=true />
<BigValue data={cheapest} value=common_price fmt='"₱"0.00' title="Cheapest RON 91 this week" comparison=area_name comparisonTitle="" />
</Grid>

## This week, by city and municipality

DOE's **common price**: the price most stations it called were charging. A dash means DOE gave no common price for that product there.

```sql this_week
select
    area_name as "City / municipality",
    max(case when product = 'RON 91' then common_price end) as "RON 91",
    max(case when product = 'RON 95' then common_price end) as "RON 95",
    max(case when product = 'RON 97' then common_price end) as "RON 97",
    max(case when product = 'RON 100' then common_price end) as "RON 100",
    max(case when product = 'DIESEL' then common_price end) as "Diesel",
    max(case when product = 'DIESEL PLUS' then common_price end) as "Diesel Plus",
    max(case when product = 'KEROSENE' then common_price end) as "Kerosene"
from warehouse.common_price
where week_start = (select max(week_start) from warehouse.common_price)
group by 1
order by 1
```

<DataTable data={this_week} rows=all fmt='"₱"0.00'>
  <Column id="City / municipality" />
  <Column id="RON 91" fmt='"₱"0.00' />
  <Column id="RON 95" fmt='"₱"0.00' />
  <Column id="RON 97" fmt='"₱"0.00' />
  <Column id="RON 100" fmt='"₱"0.00' />
  <Column id="Diesel" fmt='"₱"0.00' />
  <Column id="Diesel Plus" fmt='"₱"0.00' />
  <Column id="Kerosene" fmt='"₱"0.00' />
</DataTable>

## Price ranges this week

The lowest and highest prices DOE found per product, across every station it called in each place.

```sql ranges
select area_name, product, overall_min, overall_max
from warehouse.common_price
where week_start = (select max(week_start) from warehouse.common_price)
  and overall_min is not null
order by product_order, area_name
```

<DataTable data={ranges} groupBy=product groupsOpen=false rows=all>
  <Column id=area_name title="City / municipality" />
  <Column id=overall_min title="Lowest" fmt='"₱"0.00' />
  <Column id=overall_max title="Highest" fmt='"₱"0.00' />
</DataTable>

<Details title="About these numbers">

DOE's Visayas field office phones selected stations each week and reports *prevailing* prices: what most of them charge, not every station's price. Lapu-Lapu and Mandaue are independent cities; DOE lists them under Cebu and so does this site.
Source PDFs: [doe.gov.ph Visayas pump prices](https://doe.gov.ph/data-and-prices/liquid-fuels/retail-pump-prices/visayas-pump-prices). How the data is built and checked: [Data quality](/data-quality).

</Details>
