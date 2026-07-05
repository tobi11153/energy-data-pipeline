{{
    config(
        materialized='incremental',
        unique_key='daily_generation_key',
        incremental_strategy='delete+insert'
    )
}}

with facts as (
    select
        fact.*,
        fuel.energy_category,
        authority.balancing_authority_code as respondent,
        authority.balancing_authority_name as respondent_name
    from {{ ref('fct_hourly_generation') }} as fact
    inner join {{ ref('dim_fuel_type') }} as fuel
        on fact.fuel_type_key = fuel.fuel_type_key
    inner join {{ ref('dim_balancing_authority') }} as authority
        on fact.balancing_authority_key = authority.balancing_authority_key
    {% if is_incremental() %}
    where fact.source_loaded_at >= (
        select coalesce(max(last_source_loaded_at), cast('1900-01-01' as timestamp))
        from {{ this }}
    )
    {% endif %}
),

hourly as (
    select
        generation_date,
        generation_hour,
        balancing_authority_key,
        respondent,
        respondent_name,
        sum(greatest(generation_mwh, 0)) as gross_generation_mwh,
        sum(
            case when energy_category = 'renewable'
                then greatest(generation_mwh, 0) else 0 end
        ) as renewable_generation_mwh,
        max(source_loaded_at) as last_source_loaded_at
    from facts
    group by 1, 2, 3, 4, 5
),

daily as (
    select
        md5(cast(generation_date as varchar) || '|' || respondent) as daily_generation_key,
        generation_date,
        balancing_authority_key,
        respondent,
        respondent_name,
        round(sum(gross_generation_mwh), 2) as total_generation_mwh,
        round(sum(renewable_generation_mwh), 2) as renewable_generation_mwh,
        round(
            100.0 * sum(renewable_generation_mwh)
            / nullif(sum(gross_generation_mwh), 0),
            2
        ) as renewable_share_pct,
        round(avg(gross_generation_mwh), 2) as average_hourly_generation_mwh,
        round(max(gross_generation_mwh), 2) as peak_hourly_generation_mwh,
        max(last_source_loaded_at) as last_source_loaded_at
    from hourly
    group by 1, 2, 3, 4, 5
)

select * from daily

