from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

EIA_FUEL_TYPE_URL = "https://api.eia.gov/v2/electricity/rto/fuel-type-data/data/"


class EiaResponseError(RuntimeError):
    """Raised when EIA returns a structurally invalid response."""


class EiaClient:
    def __init__(
        self,
        api_key: str,
        respondents: tuple[str, ...],
        *,
        page_size: int = 5000,
        request_delay_seconds: float = 0.25,
        timeout_seconds: float = 30,
        base_url: str = EIA_FUEL_TYPE_URL,
        session: requests.Session | None = None,
        sleep: Any = time.sleep,
    ) -> None:
        if not 1 <= page_size <= 5000:
            raise ValueError("page_size must be between 1 and 5000")
        self.api_key = api_key
        self.respondents = respondents
        self.page_size = page_size
        self.request_delay_seconds = request_delay_seconds
        self.timeout_seconds = timeout_seconds
        self.base_url = base_url
        self.session = session or self._retrying_session()
        self.sleep = sleep

    @staticmethod
    def _retrying_session() -> requests.Session:
        retry = Retry(
            total=4,
            connect=4,
            read=4,
            status=4,
            backoff_factor=1,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",),
            respect_retry_after_header=True,
        )
        adapter = HTTPAdapter(max_retries=retry)
        session = requests.Session()
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers.update({"User-Agent": "energy-data-pipeline/0.1"})
        return session

    @staticmethod
    def _format_hour(value: datetime) -> str:
        normalized = value.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        return normalized.strftime("%Y-%m-%dT%H")

    def _params(self, start: datetime, end: datetime, offset: int) -> dict[str, Any]:
        if end <= start:
            raise ValueError("end must be later than start")
        # EIA's current hourly boundaries are inclusive. Keep start and shift the
        # inclusive API end back one hour to represent our [start, end) interval.
        inclusive_end = end - timedelta(hours=1)
        return {
            "api_key": self.api_key,
            "frequency": "hourly",
            "data[0]": "value",
            "facets[respondent][]": list(self.respondents),
            "start": self._format_hour(start),
            "end": self._format_hour(inclusive_end),
            "sort[0][column]": "period",
            "sort[0][direction]": "asc",
            "sort[1][column]": "respondent",
            "sort[1][direction]": "asc",
            "offset": offset,
            "length": self.page_size,
        }

    def iter_pages(self, start: datetime, end: datetime) -> Iterator[dict[str, Any]]:
        """Yield complete, untouched EIA response pages for an exclusive time interval."""
        offset = 0
        while True:
            response = self.session.get(
                self.base_url,
                params=self._params(start, end, offset),
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
            response_body = payload.get("response") if isinstance(payload, dict) else None
            rows = response_body.get("data") if isinstance(response_body, dict) else None
            if not isinstance(rows, list):
                error = (
                    payload.get("error", "missing response.data")
                    if isinstance(payload, dict)
                    else None
                )
                raise EiaResponseError(f"EIA response is invalid: {error}")

            try:
                total = int(response_body.get("total", len(rows)))
            except (TypeError, ValueError) as exc:
                raise EiaResponseError("EIA response.total is not an integer") from exc

            yield payload
            offset += len(rows)
            if offset >= total:
                return
            if not rows:
                raise EiaResponseError(
                    f"EIA returned an empty page at offset {offset} before total {total}"
                )
            if self.request_delay_seconds > 0:
                self.sleep(self.request_delay_seconds)
