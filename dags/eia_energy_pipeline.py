from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.decorators import dag, task
from airflow.exceptions import AirflowFailException

from energy_pipeline.alerts import send_failure_alert
from energy_pipeline.cli import parse_datetime
from energy_pipeline.config import Settings
from energy_pipeline.pipeline import (
    extract_to_lake,
    load_lake_object,
    query_warehouse_kpis,
    run_dbt,
    validate_lake_object,
)
from energy_pipeline.quality import DataQualityError


def _utc_day_interval(context: dict) -> tuple[pendulum.DateTime, pendulum.DateTime]:
    params = context.get("params", {})
    if params.get("start") and params.get("end"):
        return parse_datetime(params["start"]), parse_datetime(params["end"])
    end = context["data_interval_end"].in_timezone("UTC").start_of("day")
    return end.subtract(days=1), end


@dag(
    dag_id="eia_energy_pipeline",
    description="EIA hourly generation to S3, DuckDB/dbt marts, and quality-checked KPIs",
    schedule="0 8 * * *",
    start_date=pendulum.datetime(2024, 1, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={
        "owner": "data-engineering",
        "retries": 3,
        "retry_delay": timedelta(minutes=2),
        "retry_exponential_backoff": True,
        "max_retry_delay": timedelta(minutes=15),
        "on_failure_callback": send_failure_alert,
    },
    params={"start": "", "end": ""},
    tags=["eia", "energy", "dbt", "data-quality"],
)
def eia_energy_pipeline():
    @task
    def extract(**context) -> str:
        settings = Settings.from_env(require_api_key=True)
        start, end = _utc_day_interval(context)
        return extract_to_lake(start, end, settings)

    @task(retries=0)
    def validate(manifest_key: str) -> dict:
        settings = Settings.from_env()
        try:
            return validate_lake_object(manifest_key, settings).to_dict()
        except DataQualityError as exc:
            # Invalid data will not become valid on retry; fail fast and block all downstream tasks.
            raise AirflowFailException(str(exc)) from exc

    @task
    def load_raw(manifest_key: str, validation_report: dict) -> dict:
        del validation_report  # The parameter makes the quality gate an explicit dependency.
        settings = Settings.from_env()
        return load_lake_object(manifest_key, settings).__dict__

    @task
    def transform(load_report: dict) -> None:
        del load_report
        run_dbt(Settings.from_env())

    @task
    def publish_kpis(_: None) -> list[dict]:
        settings = Settings.from_env()
        return query_warehouse_kpis(settings, limit=10)

    manifest = extract()
    quality = validate(manifest)
    loaded = load_raw(manifest, quality)
    transformed = transform(loaded)
    publish_kpis(transformed)


dag = eia_energy_pipeline()
