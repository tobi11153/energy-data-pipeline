# Results

The CI proof run loads `tests/fixtures/eia_page.json`, builds every dbt model, and
runs the complete dbt test suite. The fixture is deliberately small enough to audit
by hand: two CISO hours and four fuel types.

## KPI query

```sql
select
    generation_date,
    respondent,
    total_generation_mwh,
    renewable_generation_mwh,
    renewable_share_pct,
    peak_hourly_generation_mwh
from main_marts.mart_daily_generation_kpis
order by generation_date desc, respondent;
```

Fixture-backed output:

| generation_date | respondent | total_generation_mwh | renewable_generation_mwh | renewable_share_pct | peak_hourly_generation_mwh |
|---|---:|---:|---:|---:|---:|
| 2025-01-01 | CISO | 21,283.00 | 4,090.00 | 19.22 | 10,903.00 |

These are gross-generation KPIs: negative net-generation adjustments and storage
charging remain in the hourly fact, but the daily production/share measures clamp
individual negative values to zero. This prevents a charging battery from being
misreported as negative production.

## Lineage query

```sql
select
    generation_hour,
    balancing_authority_key,
    fuel_type_key,
    generation_mwh,
    source_manifest_key
from main_marts.fct_hourly_generation
order by generation_hour, fuel_type_key;
```

Every fact keeps the raw interval manifest key, making a KPI row traceable back to
the exact EIA page checksum stored in S3/MinIO.

## Real-source smoke evidence

On 2026-07-15 I ran the complete local path against EIA API v2.1.13 for the exclusive
interval `2025-01-01T00:00Z` to `2025-01-01T01:00Z`, limited to CISO. The run landed
one raw page with 8 fuel rows, passed all 15 raw expectations, loaded 8 unique facts,
and completed all 38 dbt build/test nodes. The resulting one-hour KPI was 24,634 MWh
gross generation with a 54.29% renewable share.

This smoke run also caught a boundary behavior difference in the live API: hourly
`start` and `end` are currently inclusive. The client now keeps `start` unchanged and
subtracts one hour from `end` so its public interval remains `[start, end)`.

## Dashboard proof evidence

On 2026-07-15 I also ran the credential-free `make demo` path for CISO and PJM over
the exclusive interval `2025-01-01T00:00Z` to `2025-01-08T00:00Z`. It landed one
checksummed raw manifest containing 2,688 records, passed all 15 Great Expectations
checks, and completed all 38 dbt nodes without warnings or failures.

The resulting warehouse contains 2,688 hourly facts and 14 daily KPI rows. The
dashboard reports 21.31 TWh of gross generation, 2.63 TWh of renewable generation,
and a weighted 12.4% renewable share across the selected authorities. The rendered
artifact is in [dashboard.png](dashboard.png); every displayed counter is queried from
the generated DuckDB warehouse rather than embedded in the UI.

The final rerun also verified the one-command refresh path while a previous dashboard
was active. The target stops that reader before dbt rebuilds the embedded DuckDB file,
then starts the dashboard again after the warehouse tests pass.
