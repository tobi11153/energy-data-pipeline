from __future__ import annotations

import argparse
import logging
from datetime import UTC, datetime

from dotenv import load_dotenv

from energy_pipeline.config import Settings
from energy_pipeline.pipeline import (
    extract_to_lake,
    load_lake_object,
    pretty_json,
    query_warehouse_kpis,
    run_dbt,
    run_pipeline,
    validate_lake_object,
)


def parse_datetime(value: str) -> datetime:
    normalized = value.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the EIA energy data pipeline")
    subparsers = parser.add_subparsers(dest="command", required=True)

    for command in ("run", "extract"):
        subparser = subparsers.add_parser(command)
        subparser.add_argument("--start", required=True, type=parse_datetime)
        subparser.add_argument("--end", required=True, type=parse_datetime)

    for command in ("validate", "load"):
        subparser = subparsers.add_parser(command)
        subparser.add_argument("--manifest", required=True)

    subparsers.add_parser("transform")
    kpis = subparsers.add_parser("kpis")
    kpis.add_argument("--limit", type=int, default=20)
    return parser


def main() -> None:
    load_dotenv()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )
    args = build_parser().parse_args()
    settings = Settings.from_env(require_api_key=args.command in {"run", "extract"})

    if args.command == "run":
        print(pretty_json(run_pipeline(args.start, args.end, settings)))
    elif args.command == "extract":
        print(extract_to_lake(args.start, args.end, settings))
    elif args.command == "validate":
        print(pretty_json(validate_lake_object(args.manifest, settings).to_dict()))
    elif args.command == "load":
        print(pretty_json(load_lake_object(args.manifest, settings).__dict__))
    elif args.command == "transform":
        run_dbt(settings)
    elif args.command == "kpis":
        print(pretty_json(query_warehouse_kpis(settings, limit=args.limit)))


if __name__ == "__main__":
    main()
