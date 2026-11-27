select
    area_name,
    psgc_code,
    lgu_name,
    area_type,
    is_huc
from {{ ref('stg_areas') }}
