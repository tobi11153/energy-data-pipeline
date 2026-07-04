from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from energy_pipeline.eia import EiaClient


class FakeResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self.payload


class FakeSession:
    def __init__(self, payloads: list[dict[str, Any]]) -> None:
        self.payloads = iter(payloads)
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        return FakeResponse(next(self.payloads))


def test_iter_pages_paginates_and_uses_exclusive_interval() -> None:
    first = {"response": {"total": "3", "data": [{"value": "1"}, {"value": "2"}]}}
    second = {"response": {"total": "3", "data": [{"value": "3"}]}}
    session = FakeSession([first, second])
    sleeps: list[float] = []
    client = EiaClient(
        "secret",
        ("CISO",),
        page_size=2,
        request_delay_seconds=0.5,
        session=session,
        sleep=sleeps.append,
    )

    pages = list(
        client.iter_pages(
            datetime(2025, 1, 1, tzinfo=UTC),
            datetime(2025, 1, 2, tzinfo=UTC),
        )
    )

    assert pages == [first, second]
    assert [call["params"]["offset"] for call in session.calls] == [0, 2]
    assert session.calls[0]["params"]["start"] == "2025-01-01T00"
    assert session.calls[0]["params"]["end"] == "2025-01-01T23"
    assert session.calls[0]["params"]["facets[respondent][]"] == ["CISO"]
    assert sleeps == [0.5]


def test_default_session_retries_rate_limits_and_server_errors() -> None:
    session = EiaClient._retrying_session()
    retry = session.get_adapter("https://").max_retries

    assert retry.total == 4
    assert retry.backoff_factor == 1
    assert 429 in retry.status_forcelist
    assert 503 in retry.status_forcelist
