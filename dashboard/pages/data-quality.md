---
title: Cebu fuel price data quality
description: Check which DOE fuel price reports cover Cebu, review missing weeks and see which prices were excluded from the dashboard.
---

Every report DOE has published is downloaded once, parsed if possible, and recorded with its outcome. Nothing is skipped silently: a report that can't be parsed is listed here with the reason.

```sql by_year
select year(week_start) as year, parse_status as status, count(*) as reports
from warehouse.weeks
group by all
order by 1
```

<BarChart data={by_year} x=year y=reports series=status type=stacked title="Reports per year, by outcome" />

```sql totals
select
    count(*) as reports,
    count(*) filter (where parse_status = 'ok') as parsed,
    count(*) filter (where parse_status = 'failed') as failed,
    min(week_start) as oldest,
    sum(cebu_cells) as cells
from warehouse.weeks
```

<Grid cols=4>
<BigValue data={totals} value=reports title="Reports listed by DOE" />
<BigValue data={totals} value=parsed title="Parsed" />
<BigValue data={totals} value=failed title="Not parseable" />
<BigValue data={totals} value=cells fmt='#,##0' title="Cebu price cells" />
</Grid>

- **2018 to early 2023:** scanned images. Some carry an OCR text layer, but this project doesn't trust OCR'd digits, so they stay unparsed.
- **February 2023 on:** text PDFs in two layouts, parsed by position on the page and checked against DOE's own row summaries.

## Weeks without data since February 2023

```sql gaps
with w as (
    select week_start, parse_status, parse_note,
           lead(week_start) over (order by week_start) as next_week
    from warehouse.weeks
    where week_start >= '2023-02-21' and parse_status <> 'no_cebu'
)
select week_start as "week", parse_status as status, parse_note as reason
from w where parse_status <> 'ok'
union all
select unnest(generate_series(week_start + interval 7 day, next_week - interval 6 day, interval 7 day))::date,
       'not published', 'DOE lists no report for this week'
from w where date_diff('day', week_start, next_week) > 13
order by 1
```

<DataTable data={gaps} rows=all />

## Reports that couldn't be parsed

```sql failures
select week_start as week, index_label as "DOE label", parse_note as reason, source_url as source
from warehouse.weeks
where parse_status <> 'ok'
order by week_start desc
```

<DataTable data={failures} search=true rows=15>
  <Column id=week />
  <Column id="DOE label" />
  <Column id=reason wrap=true />
  <Column id=source contentType=link linkLabel="PDF" />
</DataTable>

## Cells to read with care

Typos in the source (a price of ₱8.00 or ₱6,145) are kept out of every chart. Whole-peso prices stay in, but may be Excel's rounding of a narrow cell: every brand price that falls outside DOE's own range for its row is a whole number within ₱0.50 of the bound.

```sql issues
select issue, excluded, count(*) as cells from warehouse.cell_issues group by all order by 3 desc
```

<DataTable data={issues} />

```sql excluded
select week_start as week, area_name as "place", product, column_name as "column", raw_text as "as printed"
from warehouse.cell_issues where excluded order by week_start desc
```

<DataTable data={excluded} rows=10 search=true />
