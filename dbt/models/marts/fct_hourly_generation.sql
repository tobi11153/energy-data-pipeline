{{
    config(
        materialized='incremental',
        unique_key='generation_key',
        incremental_strategy='delete+insert'
    )
}}

select
    md5(
        respondent || '|' || fuel_type || '|' || cast(generation_hour as varchar)
    ) as generation_key,
    generation_hour,
    cast(generation_hour as date) as generation_date,
    md5(respondent) as balancing_authority_key,
    md5(fuel_type) as fuel_type_key,
    generation_mwh,
    source_manifest_key,
    source_loaded_at
from {{ ref('stg_energy_generation') }}

{% if is_incremental() %}
where source_loaded_at >= (
    select coalesce(max(source_loaded_at), cast('1900-01-01' as timestamp)) from {{ this }}
)
{% endif %}

