from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


class ConfigurationError(ValueError):
    """Raised when required pipeline configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    eia_api_key: str
    eia_respondents: tuple[str, ...]
    eia_page_size: int
    eia_request_delay_seconds: float
    s3_bucket: str
    s3_endpoint_url: str | None
    aws_region: str
    duckdb_path: Path
    dbt_project_dir: Path
    dbt_profiles_dir: Path
    alert_webhook_url: str | None
    warehouse_target: str

    @classmethod
    def from_env(cls, *, require_api_key: bool = False) -> Settings:
        api_key = os.getenv("EIA_API_KEY", "").strip()
        if require_api_key and (not api_key or api_key == "replace-with-your-free-eia-key"):
            raise ConfigurationError(
                "EIA_API_KEY is required for extraction. Register for a free key at "
                "https://www.eia.gov/opendata/register.php and add it to .env."
            )

        respondents = tuple(
            item.strip().upper()
            for item in os.getenv("EIA_RESPONDENTS", "CISO,ERCO,NYIS,PJM").split(",")
            if item.strip()
        )
        if not respondents:
            raise ConfigurationError("EIA_RESPONDENTS must contain at least one code")

        page_size = int(os.getenv("EIA_PAGE_SIZE", "5000"))
        if not 1 <= page_size <= 5000:
            raise ConfigurationError("EIA_PAGE_SIZE must be between 1 and 5000")

        endpoint = os.getenv("S3_ENDPOINT_URL", "").strip() or None
        webhook = os.getenv("ALERT_WEBHOOK_URL", "").strip() or None
        warehouse_target = os.getenv("WAREHOUSE_TARGET", "local").strip().lower()
        if warehouse_target not in {"local", "snowflake"}:
            raise ConfigurationError("WAREHOUSE_TARGET must be 'local' or 'snowflake'")

        return cls(
            eia_api_key=api_key,
            eia_respondents=respondents,
            eia_page_size=page_size,
            eia_request_delay_seconds=float(os.getenv("EIA_REQUEST_DELAY_SECONDS", "0.25")),
            s3_bucket=os.getenv("S3_BUCKET", "energy-raw"),
            s3_endpoint_url=endpoint,
            aws_region=os.getenv("AWS_DEFAULT_REGION", "us-east-1"),
            duckdb_path=Path(os.getenv("DUCKDB_PATH", "data/energy.duckdb")),
            dbt_project_dir=Path(os.getenv("DBT_PROJECT_DIR", "dbt")),
            dbt_profiles_dir=Path(os.getenv("DBT_PROFILES_DIR", "dbt")),
            alert_webhook_url=webhook,
            warehouse_target=warehouse_target,
        )
