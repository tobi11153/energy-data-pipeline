from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pytest

from energy_pipeline.dashboard_data import (
    DashboardDataError,
    load_dashboard_frames,
    load_dashboard_options,
    load_warehouse_summary,
)


def build_dashboard_database(path: Path) -> None:
    with duckdb.connect(str(path)) as connection:
        connection.execute("CREATE SCHEMA raw")
        connection.execute("CREATE SCHEMA main_marts")
        connection.execute(
            """
            CREATE TABLE raw.energy_generation AS
            SELECT
                'raw/manifests/2025-01-01.json'::VARCHAR AS source_manifest_key,
                TIMESTAMPTZ '2025-01-02 08:00:00+00' AS loaded_at
            """
        )
        connection.execute(
            """
            CREATE TABLE main_marts.dim_balancing_authority AS
            SELECT 'authority-key'::VARCHAR AS balancing_authority_key,
                   'CISO'::VARCHAR AS balancing_authority_code,
                   'California ISO'::VARCHAR AS balancing_authority_name
            """
        )
        connection.execute(
            """
            CREATE TABLE main_marts.dim_fuel_type AS
            SELECT 'fuel-key'::VARCHAR AS fuel_type_key,
                   'SUN'::VARCHAR AS fuel_type_code,
                   'Solar'::VARCHAR AS fuel_type_name,
                   'renewable'::VARCHAR AS energy_category
            """
        )
        connection.execute(
            """
            CREATE TABLE main_marts.fct_hourly_generation AS
            SELECT
                TIMESTAMP '2025-01-01 00:00:00' AS generation_hour,
                DATE '2025-01-01' AS generation_date,
                'authority-key'::VARCHAR AS balancing_authority_key,
                'fuel-key'::VARCHAR AS fuel_type_key,
                120.0::DOUBLE AS generation_mwh,
                'raw/manifests/2025-01-01.json'::VARCHAR AS source_manifest_key,
                TIMESTAMPTZ '2025-01-02 08:00:00+00' AS source_loaded_at
            """
        )
        connection.execute(
            """
            CREATE TABLE main_marts.mart_daily_generation_kpis AS
            SELECT
                DATE '2025-01-01' AS generation_date,
                'CISO'::VARCHAR AS respondent,
                'California ISO'::VARCHAR AS respondent_name,
                120.0::DOUBLE AS total_generation_mwh,
                120.0::DOUBLE AS renewable_generation_mwh,
                100.0::DOUBLE AS renewable_share_pct,
                120.0::DOUBLE AS average_hourly_generation_mwh,
                120.0::DOUBLE AS peak_hourly_generation_mwh,
                TIMESTAMPTZ '2025-01-02 08:00:00+00' AS last_source_loaded_at
            """
        )


def test_dashboard_queries_filters_and_preserves_lineage(tmp_path: Path) -> None:
    database_path = tmp_path / "dashboard.duckdb"
    build_dashboard_database(database_path)

    options = load_dashboard_options(database_path)
    summary = load_warehouse_summary(database_path)
    frames = load_dashboard_frames(
        database_path,
        date(2025, 1, 1),
        date(2025, 1, 1),
        ("CISO",),
    )

    assert options.authorities == ("CISO",)
    assert options.start_date == date(2025, 1, 1)
    assert summary.raw_rows == 1
    assert summary.fact_rows == 1
    assert summary.manifest_count == 1
    assert frames.daily.iloc[0]["renewable_share_pct"] == 100
    assert frames.hourly.iloc[0]["energy_category"] == "renewable"
    assert frames.lineage.iloc[0]["source_manifest_key"].endswith("2025-01-01.json")


def test_dashboard_reports_missing_warehouse(tmp_path: Path) -> None:
    with pytest.raises(DashboardDataError, match="Warehouse not found"):
        load_dashboard_options(tmp_path / "missing.duckdb")


def test_dashboard_requires_an_authority(tmp_path: Path) -> None:
    database_path = tmp_path / "dashboard.duckdb"
    build_dashboard_database(database_path)

    with pytest.raises(ValueError, match="at least one"):
        load_dashboard_frames(database_path, date(2025, 1, 1), date(2025, 1, 1), ())
