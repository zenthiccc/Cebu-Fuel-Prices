-- One row per report DOE listed, with its parse outcome.
select
    file_id,
    source_url,
    index_label,
    cast(index_year as integer) as index_year,
    cast(week_start as date) as week_start,
    cast(nullif(week_end, '') as date) as week_end,
    cast(first_seen_at as timestamptz) as first_seen_at,
    cast(downloaded_at as timestamptz) as downloaded_at,
    file_type,
    cast(size_bytes as bigint) as size_bytes,
    nullif(layout_version, '') as layout_version,
    nullif(split_part(layout_version, ':', 1), '') as layout_family,
    parse_status,
    nullif(parse_note, '') as parse_note,
    cast(cebu_cells as integer) as cebu_cells
from {{ source('raw', 'files') }}
