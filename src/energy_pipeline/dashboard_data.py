from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import duckdb
import pandas as pd


class DashboardDataError(RuntimeError):
    """Raised when the analytics mart is unavailable or incomplete."""


@dataclass(frozen=True)
class DashboardOptions:
    start_date: date
    end_date: date
    authorities: tuple[str, ...]


@dataclass(frozen=True)
class WarehouseSummary:
    raw_rows: int
    fact_rows: int
    manifest_count: int
    authority_count: int
    latest_loaded_at: datetime
    first_generation_date: date
    last_generation_date: date


@dataclass(frozen=True)
class DashboardFrames:
    daily: pd.DataFrame
    hourly: pd.DataFrame
    lineage: pd.DataFrame


def _connect(database_path: Path) -> duckdb.DuckDBPyConnection:
    if not database_path.is_file():
        raise DashboardDataError(f"Warehouse not found at {database_path}")
    try:
        return duckdb.connect(str(database_path), read_only=True)
    except duckdb.Error as exc:
        raise DashboardDataError(f"Could not open warehouse at {database_path}: {exc}") from exc


def load_dashboard_options(database_path: Path) -> DashboardOptions:
    try:
        with _connect(database_path) as connection:
            date_range = connection.execute(
                """
                SELECT MIN(generation_date), MAX(generation_date)
                FROM main_marts.mart_daily_generation_kpis
                """
            ).fetchone()
            authorities = connection.execute(
                """
                SELECT DISTINCT respondent
                FROM main_marts.mart_daily_generation_kpis
                ORDER BY respondent
                """
            ).fetchall()
    except duckdb.Error as exc:
        raise DashboardDataError(
            "The dashboard marts are missing. Run `make demo` or `make dbt-build` first."
        ) from exc

    if not date_range or date_range[0] is None or date_range[1] is None or not authorities:
        raise DashboardDataError("The dashboard mart is empty. Load a source interval first.")

    return DashboardOptions(
        start_date=date_range[0],
        end_date=date_range[1],
        authorities=tuple(row[0] for row in authorities),
    )


def load_warehouse_summary(database_path: Path) -> WarehouseSummary:
    try:
        with _connect(database_path) as connection:
            row = connection.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM raw.energy_generation) AS raw_rows,
                    (SELECT COUNT(*) FROM main_marts.fct_hourly_generation) AS fact_rows,
                    (
                        SELECT COUNT(DISTINCT source_manifest_key)
                        FROM main_marts.fct_hourly_generation
                    ) AS manifest_count,
                    (
                        SELECT COUNT(*)
                        FROM main_marts.dim_balancing_authority
                    ) AS authority_count,
                    (
                        SELECT MAX(source_loaded_at)
                        FROM main_marts.fct_hourly_generation
                    ) AS latest_loaded_at,
                    (
                        SELECT MIN(generation_date)
                        FROM main_marts.fct_hourly_generation
                    ) AS first_generation_date,
                    (
                        SELECT MAX(generation_date)
                        FROM main_marts.fct_hourly_generation
                    ) AS last_generation_date
                """
            ).fetchone()
    except duckdb.Error as exc:
        raise DashboardDataError("Could not read warehouse observability metrics.") from exc

    if row is None or any(value is None for value in row):
        raise DashboardDataError("Warehouse observability metrics are incomplete.")
    return WarehouseSummary(*row)


def load_dashboard_frames(
    database_path: Path,
    start_date: date,
    end_date: date,
    authorities: tuple[str, ...],
) -> DashboardFrames:
    if end_date < start_date:
        raise ValueError("end_date must not be before start_date")
    if not authorities:
        raise ValueError("Select at least one balancing authority")

    authority_placeholders = ", ".join("?" for _ in authorities)
    parameters = [start_date, end_date, *authorities]
    try:
        with _connect(database_path) as connection:
            daily = connection.execute(
                f"""
                SELECT
                    generation_date,
                    respondent,
                    respondent_name,
                    total_generation_mwh,
                    renewable_generation_mwh,
                    renewable_share_pct,
                    average_hourly_generation_mwh,
                    peak_hourly_generation_mwh,
                    last_source_loaded_at
                FROM main_marts.mart_daily_generation_kpis
                WHERE generation_date BETWEEN ? AND ?
                  AND respondent IN ({authority_placeholders})
                ORDER BY generation_date, respondent
                """,
                parameters,
            ).fetchdf()
            hourly = connection.execute(
                f"""
                SELECT
                    fact.generation_hour,
                    authority.balancing_authority_code AS respondent,
                    authority.balancing_authority_name AS respondent_name,
                    fuel.fuel_type_name,
                    fuel.energy_category,
                    SUM(GREATEST(fact.generation_mwh, 0)) AS generation_mwh
                FROM main_marts.fct_hourly_generation AS fact
                INNER JOIN main_marts.dim_balancing_authority AS authority
                    ON fact.balancing_authority_key = authority.balancing_authority_key
                INNER JOIN main_marts.dim_fuel_type AS fuel
                    ON fact.fuel_type_key = fuel.fuel_type_key
                WHERE fact.generation_date BETWEEN ? AND ?
                  AND authority.balancing_authority_code IN ({authority_placeholders})
                GROUP BY 1, 2, 3, 4, 5
                ORDER BY 1, 2, 4
                """,
                parameters,
            ).fetchdf()
            lineage = connection.execute(
                f"""
                SELECT
                    fact.generation_hour,
                    authority.balancing_authority_code AS respondent,
                    fuel.fuel_type_code,
                    fact.generation_mwh,
                    fact.source_manifest_key,
                    fact.source_loaded_at
                FROM main_marts.fct_hourly_generation AS fact
                INNER JOIN main_marts.dim_balancing_authority AS authority
                    ON fact.balancing_authority_key = authority.balancing_authority_key
                INNER JOIN main_marts.dim_fuel_type AS fuel
                    ON fact.fuel_type_key = fuel.fuel_type_key
                WHERE fact.generation_date BETWEEN ? AND ?
                  AND authority.balancing_authority_code IN ({authority_placeholders})
                ORDER BY fact.generation_hour DESC, respondent, fuel.fuel_type_code
                LIMIT 100
                """,
                parameters,
            ).fetchdf()
    except duckdb.Error as exc:
        raise DashboardDataError("Could not query the selected dashboard interval.") from exc

    if daily.empty or hourly.empty:
        raise DashboardDataError("No modeled rows match the selected filters.")
    return DashboardFrames(daily=daily, hourly=hourly, lineage=lineage)
