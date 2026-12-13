with actual as (
    select file_id, count(*) as cells
    from {{ source('raw', 'price_cells') }}
    group by file_id
)
select file_id, f.cebu_cells, a.cells
from {{ ref('stg_files') }} f
full join actual a using (file_id)
where f.file_id is null
   or (f.parse_status = 'ok' and (a.cells is null or a.cells is distinct from f.cebu_cells))
   or (f.parse_status <> 'ok' and a.cells is not null)
