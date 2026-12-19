---
title: Cebu Fuel Prices
description: Compare weekly gasoline, diesel and kerosene prices across Cebu cities and municipalities. See DOE pump price ranges and the lowest reported RON 91 price.
og:
  title: Cebu Fuel Prices | Weekly Gasoline and Diesel Prices
---

```sql latest
select strftime(week_start, '%B %-d, %Y') as week_label, source_url
from warehouse.weeks
where week_start = (select max(week_start) from warehouse.common_price)
```

**Week of {latest[0].week_label}** · ₱/L &nbsp; <a class="markdown" style="white-space: nowrap" href={latest[0].source_url}>DOE report (PDF)</a>

```sql headline
-- Keep both cards even when DOE omits a product or all of Cebu City.
with city as (
    select * from warehouse.common_price
    where area_name = 'Cebu City'
      and week_start = (select max(week_start) from warehouse.common_price)
)
select p.product, c.common_price, c.overall_min, c.overall_max,
       w.change, strftime(w.prev_week_start, '%b %-d, %Y') as comparison_week
from (values ('RON 91'), ('DIESEL')) p(product)
left join city c using (product)
left join warehouse.week_over_week w using (area_name, product, week_start)
order by p.product desc
```

```sql cheapest
with prices as (
    select area_name, overall_min
    from warehouse.common_price
    where product = 'RON 91'
      and week_start = (select max(week_start) from warehouse.common_price)
)
select min(overall_min) as price, string_agg(area_name, ', ' order by area_name) as places
from prices
where overall_min = (select min(overall_min) from prices)
```

<PriceHighlights prices={headline} cheapest={cheapest[0]} />

## Common prices by city and municipality

The **common price** is what most stations surveyed by the Department of Energy (DOE) charged per liter. A dash means DOE gave no common price. See the [price ranges](#price-ranges-this-week) for the lowest and highest prices recorded.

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

```sql not_listed
-- Places DOE listed in any of the previous 8 reports but not in the latest one.
with weeks as (
    select distinct week_start from warehouse.common_price order by week_start desc limit 9
),
latest as (select max(week_start) as week_start from weeks)
select string_agg(distinct area_name, ', ' order by area_name) as places
from warehouse.common_price
where week_start in (select week_start from weeks)
  and week_start < (select week_start from latest)
  and area_name not in (
      select area_name from warehouse.common_price where week_start = (select week_start from latest)
  )
```

{#if not_listed[0].places}

Not in this report, though DOE listed them in recent weeks: <Value data={not_listed} column=places />.

{/if}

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
