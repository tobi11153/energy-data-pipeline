# Energy Grid Data Pipeline

[![CI](https://github.com/tobi11153/energy-data-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/tobi11153/energy-data-pipeline/actions/workflows/ci.yml)

An end-to-end data pipeline that collects real hourly U.S. electricity generation,
lands immutable API responses in an S3-compatible raw lake, enforces a quality gate,
builds dimensional KPI marts with Airflow and dbt, and delivers them through an
interactive Streamlit dashboard.

I built this as a small production-shaped system rather than a collection of scripts:
the scheduler owns retries and dependencies, invalid data stops the run, reruns are
idempotent, and the default development path has no cloud bill.

![U.S. Grid Pulse dashboard](docs/dashboard.png)

## See it in five minutes

The fastest local demo path needs Docker but no personal API key:

```bash
git clone https://github.com/tobi11153/energy-data-pipeline.git
cd energy-data-pipeline
make demo
```

Open <http://localhost:8501>. The command extracts a fixed seven-day historical
interval for CISO and PJM using EIA's public demo key, lands the untouched response,
runs all 15 raw expectations, builds and tests all 38 dbt nodes, and starts the
dashboard. On 2026-07-15 this path processed 2,688 real source rows into 14 daily KPI
rows covering 2025-01-01 through 2025-01-07.

The demo stops an existing dashboard before rebuilding the embedded DuckDB warehouse,
then restarts it after dbt succeeds. This gives the local writer exclusive file access
while preserving the one-command review path.

If the public API is unavailable, `make demo-fixture` starts the same dashboard from
the small committed CI fixture. Generated databases stay gitignored.

What a reviewer can verify from the dashboard:

- weighted generation and renewable KPIs rather than hard-coded presentation values;
- hourly fuel-category mix and daily balancing-authority comparisons;
- raw-row, modeled-fact, manifest, authority, coverage, and last-load evidence; and
- row-level lineage from a modeled fact back to its checksummed raw manifest.

## Problem and business context

Grid analysts need a consistent daily view of how much electricity each balancing
authority produced, which fuels contributed, and what share came from renewables.
The source is operational data, so the pipeline also has to cope with late revisions,
negative net-generation adjustments, pagination, throttling, and API failures.

The mart answers questions such as:

- How much electricity did CISO, ERCOT, NYISO, and PJM generate yesterday?
- What was each authority's renewable share and peak hourly generation?
- Which exact raw API payload produced a fact row?
- Did a rerun revise existing records or accidentally duplicate them?

## Architecture

![Pipeline architecture](docs/architecture.png)

Airflow extracts a closed UTC day from EIA, writing each response page unchanged to
S3 (MinIO locally) plus a manifest with counts and SHA-256 checksums. Great
Expectations validates the combined batch before an idempotent raw-table upsert.
dbt then builds staging views, dimensions, an incremental hourly fact, and an
incremental daily KPI mart. Any failed task is logged and optionally sent to a
webhook. The dashboard reads the marts in read-only mode and exposes the same raw-to-
fact manifest lineage used for debugging.

The editable Mermaid source is in [docs/architecture.mmd](docs/architecture.mmd).

## Stack and why

| Component | Choice | Reason |
|---|---|---|
| Source | EIA API v2 | Public, current operational energy data with real pagination and revisions |
| Extraction | Python + Requests | Explicit timeouts, retry policy, throttling, and testable pagination |
| Orchestration | Apache Airflow | Scheduling, dependency state, exponential retries, and failure callbacks |
| Raw lake | AWS S3 / MinIO | Original response retention; MinIO gives the same interface locally |
| Quality | Great Expectations + dbt tests | Raw-contract checks before loading and relational checks after modeling |
| Transform | dbt | Reviewable SQL lineage from staging to dimensional marts |
| Warehouse | DuckDB / Snowflake | Free reproducible local loop, then a production-shaped proof target |
| Analytics | Streamlit + Altair | Filterable KPI delivery with warehouse and lineage evidence |
| Delivery | Docker Compose + GitHub Actions | Consistent Python 3.11 runtime and checks on every push |
| Infrastructure | Terraform | Optional encrypted, versioned production S3 bucket |

## Data source

The pipeline uses the U.S. Energy Information Administration's
[Hourly Electric Grid Monitor](https://www.eia.gov/electricity/gridmonitor/dashboard/electric_overview/US48/US48)
through the
[`electricity/rto/fuel-type-data` API v2 route](https://www.eia.gov/opendata/browser/electricity/rto/fuel-type-data).
It requests hourly net generation by balancing authority and fuel type. A free EIA
API key is available from the [Open Data registration page](https://www.eia.gov/opendata/register.php).

EIA caps JSON responses at 5,000 rows. The client follows `response.total` with
`offset`/`length`, sorts deterministically, respects a configurable delay, retries
429 and transient 5xx responses, and honors `Retry-After`.

## Pipeline steps

1. `extract` requests a `[start, end)` UTC interval. Because EIA's current hourly end
   boundary is inclusive, the client shifts only that API boundary back one hour
   without changing the internal interval contract.
2. Each response page is stored unchanged at a deterministic raw key. A separate
   interval manifest records object keys, row counts, checksums, and extraction time.
3. `validate` combines the manifest's pages and applies the raw quality suite. It has
   zero retries because deterministic bad data will not improve by waiting.
4. `load_raw` deletes/reinserts matching natural keys in one transaction. A rerun has
   the same row count; a source revision replaces the value and manifest lineage.
5. `dbt build` creates `stg_energy_generation`, authority/fuel dimensions,
   `fct_hourly_generation`, and `mart_daily_generation_kpis`.
6. `publish_kpis` queries the newest daily rows so the run log contains a consumable
   result as well as task status.
7. The read-only dashboard queries the daily mart and hourly fact for interactive KPI,
   trend, comparison, and source-lineage views.

The DAG runs daily at 08:00 UTC and processes the previous closed UTC calendar day.
Only one run may write the local DuckDB file at a time.

## Data quality and tests

| Layer | Check | What it catches |
|---|---|---|
| Raw | Required fields and non-null values | API contract drift and incomplete rows |
| Raw | Hour format and respondent format | Misparsed periods and invalid authority codes |
| Raw | Published fuel-code accepted set | New/incorrect categories requiring an explicit modeling decision |
| Raw | Numeric range and `megawatthours` unit | Corruption, unit changes, and nonnumeric values |
| Raw | Compound natural-key uniqueness | Duplicate page/record ingestion |
| Staging | Accepted fuel categories and unit | Transformation drift |
| Marts | Unique/not-null surrogate keys | Broken dimensional grain |
| Marts | Fact-to-dimension relationships | Orphan foreign keys |
| Marts | Nonnegative totals and 0–100 renewable share | Invalid business outputs |

`tests/test_dag_failure.py` executes the real DAG quality callable with a failing
report, verifies `AirflowFailException`, confirms the downstream load uses
`all_success`, and invokes the configured webhook callback. The suite also covers
pagination boundaries, raw preservation, alert payloads, and idempotent revisions.

## Trade-offs and decisions

### ELT instead of traditional ETL

Raw pages are retained before transformation, then dbt performs the modeling in the
warehouse. This preserves replay/debug evidence and keeps business SQL visible. It
does mean the raw loader has to normalize JSON into a relational landing table before
dbt can start.

### Validation at two boundaries

Raw checks halt obviously unsafe data before it reaches warehouse tables. dbt tests
then protect dimensional relationships and business KPIs. Doing only ingestion
validation would miss modeling bugs; doing only output validation would load malformed
data and make the failure harder to diagnose.

### Incremental facts, rebuilt dimensions

The hourly fact and daily KPI mart use `delete+insert` incremental models keyed at
their declared grain. Source `loaded_at` catches EIA revisions to old periods.
Dimensions are small enough to rebuild, which is simpler than maintaining slowly
changing history that the source does not meaningfully provide. `dbt build
--full-refresh` remains the recovery path after model logic changes.

### DuckDB locally, Snowflake for the proof run

DuckDB keeps the full developer loop reproducible and free. Snowflake exercises a
separate connector, permissions, network, and warehouse behavior, so local parity is
not perfect. The SQL macros isolate the timestamp syntax difference, and both targets
share the same model graph/tests. The optional Snowflake image is kept out of normal
local builds to reduce install time and dependencies.

### Gross generation for daily shares

EIA net-generation records can be negative because of revisions or storage charging.
The hourly fact preserves those values. Production and renewable-share KPIs sum
`greatest(value, 0)` so consumption is not labeled negative generation; analysts can
still query the unmodified fact for net behavior.

## Failure handling and monitoring

| Failure | Behavior |
|---|---|
| 429, connection error, transient 5xx | Requests retries four times with backoff; Airflow retries the task three times exponentially |
| Invalid/missing API key | Extraction fails; no raw manifest or downstream work is produced |
| Empty/malformed/invalid batch | Quality task fails immediately with no retry; all downstream tasks are blocked |
| Warehouse/dbt failure | Transaction rolls back where applicable; task retries and the idempotent keys make replay safe |
| Any final task failure | Airflow logs contextual DAG/task/run details and posts them when `ALERT_WEBHOOK_URL` is set |

The callback intentionally treats webhook delivery as best effort: monitoring trouble
is logged without replacing the original pipeline exception.

## How to run

Prerequisites: Docker Engine with Compose and `make`. The image pins Python 3.11, so
host Python is not required.

```bash
git clone https://github.com/tobi11153/energy-data-pipeline.git
cd energy-data-pipeline
cp .env.example .env
# Put your free EIA key in .env, then:
# On Linux, set AIRFLOW_UID in .env to the output of: id -u
make up
```

Airflow is at <http://localhost:8080> (`airflow` / `airflow`) and MinIO is at
<http://localhost:9001> (`minio` / `minio123` by default).

Start the dashboard against the default local warehouse with:

```bash
make dashboard
```

It is available at <http://localhost:8501>. Use `make demo` instead when the default
warehouse has not been populated yet.

Run a bounded interval directly through the same application functions:

```bash
START=2025-01-01 END=2025-01-02 make run
make kpis
```

Or trigger the DAG in the UI. To backfill an explicit day:

```bash
docker compose exec airflow-scheduler airflow dags trigger eia_energy_pipeline \
  --conf '{"start":"2025-01-01","end":"2025-01-02"}'
```

Run verification and clean up:

```bash
make test
make lint
make dbt-build
make down
```

`make reset` also deletes local Postgres/MinIO volumes. Raw objects and `.duckdb` files
are gitignored.

### Snowflake proof run

Create a trial only after the local pipeline is stable. Set the `SNOWFLAKE_*` values,
`WAREHOUSE_TARGET=snowflake`, `SNOWFLAKE_RAW_SCHEMA=RAW`, and point the S3 variables
at your AWS bucket (`S3_ENDPOINT_URL` may be left empty for boto3's normal AWS
endpoint). Keep the warehouse safe by enabling auto-suspend:

```sql
alter warehouse COMPUTE_WH set auto_suspend = 60 auto_resume = true;
```

Then build/run the optional adapter image:

```bash
docker compose --profile snowflake build pipeline-snowflake
docker compose --profile snowflake run --rm --no-deps pipeline-snowflake \
  energy-pipeline run --start 2025-01-01 --end 2025-01-02
```

The Snowflake loader creates `RAW.ENERGY_GENERATION`, merges the natural key in a
transaction, and dbt builds the same graph in `<SNOWFLAKE_SCHEMA>_STAGING` and
`<SNOWFLAKE_SCHEMA>_MARTS`. The Terraform under `infra/` provisions a private,
encrypted, versioned S3 raw bucket.

To orchestrate the Snowflake target through Airflow as well, set
`PIPELINE_IMAGE_TARGET=snowflake`, rebuild with `make build`, then use `make up` and
trigger the same DAG.

## Results

The fixture-backed CI run produces 21,283 MWh of gross CISO generation, 4,090 MWh of
renewables, and a 19.22% renewable share for its two sample hours. The complete query,
output table, KPI semantics, and a lineage query are in [docs/results.md](docs/results.md).

After a real EIA run:

```bash
make kpis
```

returns the newest daily KPI rows directly from the selected warehouse.

### Dashboard proof run

The captured dashboard above comes from the reproducible `make demo` path, not a
mocked UI dataset. Its 2,688 raw rows produced 2,688 modeled hourly facts, one
checksummed interval manifest, two authorities, and 14 daily KPI rows. Across that
week the selected authorities generated 21.31 TWh gross and 2.63 TWh renewable, a
weighted renewable share of 12.4%.

## Next steps

- Deploy the read-only dashboard and capture the Snowflake proof run.
- Add data freshness thresholds that account for EIA publication lag.
- Store manifest/checksum audit rows in a dedicated observability mart.
- Move production secrets to AWS Secrets Manager or Airflow's secrets backend.
- Add authority-specific anomaly thresholds learned from trailing history.

## Repository map

```text
src/energy_pipeline/   extraction, storage, validation, loaders, alerts, CLI
dags/                  Airflow orchestration
dashboard/             Streamlit KPI, trend, comparison, and lineage interface
dbt/                   staging, dimensions, fact, KPI mart, and dbt tests
tests/                 unit, integration, and DAG failure-path tests
docs/                  architecture source/render and result evidence
infra/                 optional AWS S3 Terraform
.github/workflows/     lint, tests, fixture load, dbt build
```
