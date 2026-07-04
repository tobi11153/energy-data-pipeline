from __future__ import annotations

import json
import os
from pathlib import Path

from energy_pipeline.loader import load_pages_to_duckdb
from energy_pipeline.quality import validate_raw_pages

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "eia_page.json"


def main() -> None:
    page = json.loads(FIXTURE.read_text(encoding="utf-8"))
    validate_raw_pages([page])
    result = load_pages_to_duckdb(
        [page],
        Path(os.getenv("DUCKDB_PATH", ROOT / "data" / "energy.duckdb")),
        "fixtures/eia_page.json",
    )
    print(f"Loaded {result.rows_in_batch} fixture rows ({result.rows_in_table} total)")


if __name__ == "__main__":
    main()
