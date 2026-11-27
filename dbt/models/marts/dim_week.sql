-- Every week DOE published a report for, with what happened to it.
select
    week_start,
    coalesce(week_end, week_start + interval 6 day)::date as week_end,
    index_label,
    parse_status,
    parse_note,
    layout_family,
    cebu_cells,
    file_id,
    source_url,
    first_seen_at
from {{ ref('stg_files') }}
