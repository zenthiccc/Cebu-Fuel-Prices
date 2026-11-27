-- Cells kept out of the marts, and cells to read with care, for the data-quality page.
select
    week_start,
    area as area_name,
    product,
    column_name,
    raw_text,
    price_min,
    price_max,
    case
        when is_out_of_range then 'out of range (typo in the source)'
        when is_inverted then 'min above max'
        else 'whole peso (may be rounded)'
    end as issue,
    is_out_of_range or is_inverted as excluded,
    file_id
from {{ ref('stg_price_cells') }}
where is_out_of_range or is_inverted or has_whole_peso
