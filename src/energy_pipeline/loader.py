from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from energy_pipeline.quality import rows_from_pages


@dataclass(frozen=True)
class LoadResult:
    rows_in_batch: int
    rows_in_table: int


def _record_hash(row: dict[str, Any]) -> str:
    canonical = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_pages_to_duckdb(
    pages: list[dict[str, Any]],
    database_path: Path,
    manifest_key: str,
) -> LoadResult:
    """Idempotently upsert a validated batch into the local warehouse raw schema."""
    rows = rows_from_pages(pages)
    if not rows:
        raise ValueError("Cannot load an empty raw batch")

    records = [
        {
            "period": row["period"],
            "respondent": row["respondent"],
            "respondent_name": row["respondent-name"],
            "fuel_type": row["fueltype"],
            "type_name": row["type-name"],
            "value": float(row["value"]),
            "value_units": row["value-units"],
            "source_manifest_key": manifest_key,
            "record_hash": _record_hash(row),
        }
        for row in rows
    ]
    frame = pd.DataFrame.from_records(records)
    database_path.parent.mkdir(parents=True, exist_ok=True)

    with duckdb.connect(str(database_path)) as connection:
        connection.execute("CREATE SCHEMA IF NOT EXISTS raw")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS raw.energy_generation (
                period VARCHAR NOT NULL,
                respondent VARCHAR NOT NULL,
                respondent_name VARCHAR NOT NULL,
                fuel_type VARCHAR NOT NULL,
                type_name VARCHAR NOT NULL,
                value DOUBLE NOT NULL,
                value_units VARCHAR NOT NULL,
                source_manifest_key VARCHAR NOT NULL,
                record_hash VARCHAR NOT NULL,
                loaded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (period, respondent, fuel_type)
            )
            """
        )
        connection.register("incoming_energy", frame)
        connection.execute("BEGIN TRANSACTION")
        try:
            connection.execute(
                """
                INSERT OR REPLACE INTO raw.energy_generation (
                    period,
                    respondent,
                    respondent_name,
                    fuel_type,
                    type_name,
                    value,
                    value_units,
                    source_manifest_key,
                    record_hash,
                    loaded_at
                )
                SELECT
                    period,
                    respondent,
                    respondent_name,
                    fuel_type,
                    type_name,
                    value,
                    value_units,
                    source_manifest_key,
                    record_hash,
                    CURRENT_TIMESTAMP
                FROM incoming_energy
                """
            )
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise

        total = connection.execute("SELECT COUNT(*) FROM raw.energy_generation").fetchone()[0]
        connection.unregister("incoming_energy")

    return LoadResult(rows_in_batch=len(frame), rows_in_table=int(total))
