{{ config(materialized='table') }}

select
    md5(fuel_type) as fuel_type_key,
    fuel_type as fuel_type_code,
    max(fuel_type_name) as fuel_type_name,
    case
        when fuel_type in ('GEO', 'SUN', 'WAT', 'WND', 'WNB') then 'renewable'
        when fuel_type in ('BAT', 'OES', 'PS', 'SNB', 'UES') then 'storage'
        when fuel_type in ('COL', 'NG', 'OIL') then 'fossil'
        when fuel_type = 'NUC' then 'nuclear'
        else 'other'
    end as energy_category
from {{ ref('stg_energy_generation') }}
group by fuel_type

