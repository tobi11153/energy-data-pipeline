from __future__ import annotations

from pathlib import Path

import duckdb

from energy_pipeline.loader import load_pages_to_duckdb


def test_load_is_idempotent_and_updates_revised_values(tmp_path: Path, copy_page) -> None:
    database = tmp_path / "energy.duckdb"
    first_page = copy_page()

    first = load_pages_to_duckdb([first_page], database, "manifest/first.json")
    repeated = load_pages_to_duckdb([first_page], database, "manifest/first.json")

    assert first.rows_in_batch == 2
    assert first.rows_in_table == 2
    assert repeated.rows_in_table == 2

    revised_page = copy_page()
    revised_page["response"]["data"][0]["value"] = "7000"
    revised = load_pages_to_duckdb([revised_page], database, "manifest/revised.json")

    assert revised.rows_in_table == 2
    with duckdb.connect(str(database), read_only=True) as connection:
        value, manifest = connection.execute(
            """
            SELECT value, source_manifest_key
            FROM raw.energy_generation
            WHERE fuel_type = 'NG'
            """
        ).fetchone()
    assert value == 7000
    assert manifest == "manifest/revised.json"
