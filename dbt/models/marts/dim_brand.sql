-- One row per brand series; PTT and JETTI are one column of DOE's table over time.
select
    brand_key,
    any_value(brand_name) as brand_name,
    string_agg(distinct brand, ' / ' order by brand) as doe_column_names,
    any_value(note) as note
from {{ ref('brands') }}
group by brand_key
