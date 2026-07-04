from __future__ import annotations

import json
import logging
import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb

from energy_pipeline.alerts import send_failure_alert
from energy_pipeline.config import Settings
from energy_pipeline.eia import EiaClient
from energy_pipeline.loader import LoadResult, load_pages_to_duckdb
from energy_pipeline.quality import ValidationReport, validate_raw_pages
from energy_pipeline.storage import S3RawStore

LOGGER = logging.getLogger(__name__)


def make_store(settings: Settings) -> S3RawStore:
    return S3RawStore(
        settings.s3_bucket,
        endpoint_url=settings.s3_endpoint_url,
        region_name=settings.aws_region,
    )


def extract_to_lake(
    start: datetime,
    end: datetime,
    settings: Settings,
    *,
    store: S3RawStore | None = None,
    client: EiaClient | None = None,
) -> str:
    destination = store or make_store(settings)
    source = client or EiaClient(
        settings.eia_api_key,
        settings.eia_respondents,
        page_size=settings.eia_page_size,
        request_delay_seconds=settings.eia_request_delay_seconds,
    )
    pages = list(source.iter_pages(start, end))
    manifest_key = destination.land_pages(pages, start, end)
    LOGGER.info("Landed %s EIA page(s) with manifest %s", len(pages), manifest_key)
    return manifest_key


def validate_lake_object(
    manifest_key: str,
    settings: Settings,
    *,
    store: S3RawStore | None = None,
) -> ValidationReport:
    pages = (store or make_store(settings)).read_manifest_pages(manifest_key)
    report = validate_raw_pages(pages)
    LOGGER.info("Validated %s raw records", report.record_count)
    return report


def load_lake_object(
    manifest_key: str,
    settings: Settings,
    *,
    store: S3RawStore | None = None,
) -> LoadResult:
    pages = (store or make_store(settings)).read_manifest_pages(manifest_key)
    if settings.warehouse_target == "snowflake":
        from energy_pipeline.snowflake_loader import load_pages_to_snowflake

        result = load_pages_to_snowflake(pages, manifest_key)
    else:
        result = load_pages_to_duckdb(pages, settings.duckdb_path, manifest_key)
    LOGGER.info("Loaded %s records; raw table now has %s", *result.__dict__.values())
    return result


def run_dbt(settings: Settings, *, executable: str = "dbt") -> None:
    environment = os.environ.copy()
    environment["DUCKDB_PATH"] = str(settings.duckdb_path)
    command = [
        executable,
        "build",
        "--project-dir",
        str(settings.dbt_project_dir),
        "--profiles-dir",
        str(settings.dbt_profiles_dir),
        "--target",
        settings.warehouse_target,
    ]
    result = subprocess.run(
        command,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.stdout:
        LOGGER.info("dbt output:\n%s", result.stdout)
    if result.returncode:
        if result.stderr:
            LOGGER.error("dbt errors:\n%s", result.stderr)
        raise subprocess.CalledProcessError(
            result.returncode, command, output=result.stdout, stderr=result.stderr
        )


def query_kpis(database_path: Path, *, limit: int = 20) -> list[dict[str, Any]]:
    with duckdb.connect(str(database_path), read_only=True) as connection:
        cursor = connection.execute(
            """
            SELECT *
            FROM main_marts.mart_daily_generation_kpis
            ORDER BY generation_date DESC, respondent
            LIMIT ?
            """,
            [limit],
        )
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def query_warehouse_kpis(settings: Settings, *, limit: int = 20) -> list[dict[str, Any]]:
    if settings.warehouse_target == "snowflake":
        from energy_pipeline.snowflake_loader import query_snowflake_kpis

        return query_snowflake_kpis(limit=limit)
    return query_kpis(settings.duckdb_path, limit=limit)


def run_pipeline(start: datetime, end: datetime, settings: Settings) -> dict[str, Any]:
    try:
        manifest_key = extract_to_lake(start, end, settings)
        validation = validate_lake_object(manifest_key, settings)
        load = load_lake_object(manifest_key, settings)
        run_dbt(settings)
        return {
            "manifest_key": manifest_key,
            "validation": validation.to_dict(),
            "load": load.__dict__,
            "kpis": query_warehouse_kpis(settings),
        }
    except Exception as exc:
        send_failure_alert(
            {
                "dag_id": "local_energy_pipeline",
                "task_id": "run",
                "run_id": f"{start.isoformat()}__{end.isoformat()}",
                "exception": exc,
            }
        )
        raise


def pretty_json(value: Any) -> str:
    return json.dumps(value, indent=2, default=str)
