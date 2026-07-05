with source as (
    select * from {{ source('raw', 'energy_generation') }}
),

renamed as (
    select
        {{ parse_eia_hour('period') }} as generation_hour,
        upper(trim(respondent)) as respondent,
        trim(respondent_name) as respondent_name,
        upper(trim(fuel_type)) as fuel_type,
        trim(type_name) as fuel_type_name,
        cast(value as double) as generation_mwh,
        lower(trim(value_units)) as value_units,
        source_manifest_key,
        record_hash,
        loaded_at as source_loaded_at
    from source
)

select * from renamed

