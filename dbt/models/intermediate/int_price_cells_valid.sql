-- Cells fit for analysis: in the plausible price range and not inverted.
-- The rest stay visible in stg_price_cells and in dq_cell_issues.
select *
from {{ ref('stg_price_cells') }}
where not is_out_of_range
  and not is_inverted
