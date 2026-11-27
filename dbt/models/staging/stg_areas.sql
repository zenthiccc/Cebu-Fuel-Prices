-- Places DOE reports on: every Cebu city/municipality, plus extra areas from lgu_aliases
-- (a barangay listed as its own area). Spelling aliases map onto an existing name.
with lgus as (
    select
        lgu_name as area_name,
        psgc_code,
        lgu_name,
        lgu_type as area_type,
        is_huc
    from {{ ref('cebu_lgus') }}
),

extra as (
    select distinct
        a.area_name,
        a.psgc_code,
        l.lgu_name,
        'barangay' as area_type,
        false as is_huc
    from {{ ref('lgu_aliases') }} a
    join {{ ref('cebu_lgus') }} l using (psgc_code)
    where a.area_name not in (select area_name from lgus)
)

select * from lgus
union all
select * from extra
