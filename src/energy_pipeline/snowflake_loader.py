from __future__ import annotations

import os
import re
from typing import Any

from energy_pipeline.loader import LoadResult, _record_hash
from energy_pipeline.quality import rows_from_pages

SAFE_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")


def _identifier(value: str) -> str:
    if not SAFE_IDENTIFIER.fullmatch(value):
        raise ValueError(f"Unsafe Snowflake identifier: {value!r}")
    return f'"{value.upper()}"'


def snowflake_connection_parameters() -> dict[str, str]:
    names = {
        "account": "SNOWFLAKE_ACCOUNT",
        "user": "SNOWFLAKE_USER",
        "password": "SNOWFLAKE_PASSWORD",
        "role": "SNOWFLAKE_ROLE",
        "warehouse": "SNOWFLAKE_WAREHOUSE",
        "database": "SNOWFLAKE_DATABASE",
    }
    values = {key: os.getenv(env_name, "").strip() for key, env_name in names.items()}
    missing = [names[key] for key, value in values.items() if not value]
    if missing:
        raise ValueError(f"Missing Snowflake configuration: {', '.join(missing)}")
    return values


def connect_to_snowflake() -> Any:
    try:
        import snowflake.connector
    except ImportError as exc:
        raise RuntimeError(
            "Snowflake support is not installed. Run `pip install -r requirements-snowflake.txt`."
        ) from exc
    return snowflake.connector.connect(
        **snowflake_connection_parameters(),
        autocommit=False,
        session_parameters={"QUERY_TAG": "energy_data_pipeline_load"},
    )


def load_pages_to_snowflake(
    pages: list[dict[str, Any]],
    manifest_key: str,
    *,
    connection: Any | None = None,
) -> LoadResult:
    """Idempotently merge a validated raw batch into Snowflake."""
    rows = rows_from_pages(pages)
    if not rows:
        raise ValueError("Cannot load an empty raw batch")

    records = [
        (
            row["period"],
            row["respondent"],
            row["respondent-name"],
            row["fueltype"],
            row["type-name"],
            float(row["value"]),
            row["value-units"],
            manifest_key,
            _record_hash(row),
        )
        for row in rows
    ]
    schema = _identifier(os.getenv("SNOWFLAKE_RAW_SCHEMA", "RAW"))
    owns_connection = connection is None
    warehouse = connection or connect_to_snowflake()
    cursor = warehouse.cursor()
    try:
        cursor.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        cursor.execute(f"USE SCHEMA {schema}")
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS ENERGY_GENERATION (
                PERIOD VARCHAR NOT NULL,
                RESPONDENT VARCHAR NOT NULL,
                RESPONDENT_NAME VARCHAR NOT NULL,
                FUEL_TYPE VARCHAR NOT NULL,
                TYPE_NAME VARCHAR NOT NULL,
                VALUE FLOAT NOT NULL,
                VALUE_UNITS VARCHAR NOT NULL,
                SOURCE_MANIFEST_KEY VARCHAR NOT NULL,
                RECORD_HASH VARCHAR NOT NULL,
                LOADED_AT TIMESTAMP_TZ NOT NULL DEFAULT CURRENT_TIMESTAMP(),
                PRIMARY KEY (PERIOD, RESPONDENT, FUEL_TYPE)
            )
            """
        )
        cursor.execute("CREATE OR REPLACE TEMP TABLE INCOMING_ENERGY LIKE ENERGY_GENERATION")
        cursor.executemany(
            """
            INSERT INTO INCOMING_ENERGY (
                PERIOD, RESPONDENT, RESPONDENT_NAME, FUEL_TYPE, TYPE_NAME,
                VALUE, VALUE_UNITS, SOURCE_MANIFEST_KEY, RECORD_HASH, LOADED_AT
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP())
            """,
            records,
        )
        cursor.execute(
            """
            DELETE FROM ENERGY_GENERATION AS target
            USING INCOMING_ENERGY AS source
            WHERE target.PERIOD = source.PERIOD
              AND target.RESPONDENT = source.RESPONDENT
              AND target.FUEL_TYPE = source.FUEL_TYPE
            """
        )
        cursor.execute("INSERT INTO ENERGY_GENERATION SELECT * FROM INCOMING_ENERGY")
        cursor.execute("SELECT COUNT(*) FROM ENERGY_GENERATION")
        total = int(cursor.fetchone()[0])
        warehouse.commit()
    except Exception:
        warehouse.rollback()
        raise
    finally:
        cursor.close()
        if owns_connection:
            warehouse.close()
    return LoadResult(rows_in_batch=len(records), rows_in_table=total)


def query_snowflake_kpis(*, limit: int = 20, connection: Any | None = None) -> list[dict[str, Any]]:
    schema = os.getenv("SNOWFLAKE_SCHEMA", "ANALYTICS") + "_MARTS"
    qualified_table = f"{_identifier(schema)}.{_identifier('MART_DAILY_GENERATION_KPIS')}"
    owns_connection = connection is None
    warehouse = connection or connect_to_snowflake()
    cursor = warehouse.cursor()
    try:
        cursor.execute(
            f"SELECT * FROM {qualified_table} ORDER BY GENERATION_DATE DESC, RESPONDENT LIMIT %s",
            (limit,),
        )
        columns = [description[0].lower() for description in cursor.description]
        return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
    finally:
        cursor.close()
        if owns_connection:
            warehouse.close()
