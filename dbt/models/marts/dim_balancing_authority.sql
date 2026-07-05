{{ config(materialized='table') }}

select
    md5(respondent) as balancing_authority_key,
    respondent as balancing_authority_code,
    max(respondent_name) as balancing_authority_name
from {{ ref('stg_energy_generation') }}
group by respondent

