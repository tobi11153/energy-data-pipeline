from __future__ import annotations

from typing import Any

from energy_pipeline.alerts import send_failure_alert


class GoodResponse:
    def raise_for_status(self) -> None:
        return None


def test_failure_alert_posts_context() -> None:
    calls: list[tuple[str, dict[str, str], int]] = []

    def post(url: str, *, json: dict[str, str], timeout: int) -> GoodResponse:
        calls.append((url, json, timeout))
        return GoodResponse()

    delivered = send_failure_alert(
        {
            "dag_id": "pipeline",
            "task_id": "validate",
            "run_id": "scheduled__1",
            "exception": ValueError("bad data"),
        },
        webhook_url="https://alerts.example.test/hook",
        post=post,
    )

    assert delivered is True
    assert calls[0][0] == "https://alerts.example.test/hook"
    assert "task=validate" in calls[0][1]["text"]
    assert "bad data" in calls[0][1]["text"]


def test_missing_webhook_still_logs_failure(caplog: Any) -> None:
    delivered = send_failure_alert({"exception": RuntimeError("boom")}, webhook_url="")

    assert delivered is False
    assert "boom" in caplog.text
