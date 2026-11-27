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
-- Cebu City's latest report with a COMMON price, per product. DOE sometimes gives
-- no COMMON price there (week of Nov 24, 2026), so this isn't always the latest week.
select product, common_price, change, week_start
from warehouse.week_over_week
where area_name = 'Cebu City'
qualify row_number() over (partition by product order by week_start desc) = 1
```

```sql headline_stale
select string_agg(distinct strftime(week_start, '%B %-d, %Y'), ' and ') as weeks
from ${headline}
where product in ('RON 91', 'DIESEL')
  and week_start < (select max(week_start) from warehouse.common_price)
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

{#if headline_stale[0].weeks}

DOE gave no common price for Cebu City in the latest report, so the Cebu City figures above are from the week of <Value data={headline_stale} column=weeks />.

{/if}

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
