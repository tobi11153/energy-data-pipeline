from __future__ import annotations

import logging
import os
from collections.abc import Callable, Mapping
from typing import Any

import requests

LOGGER = logging.getLogger(__name__)


def build_failure_message(context: Mapping[str, Any]) -> str:
    task_instance = context.get("task_instance") or context.get("ti")
    task_id = getattr(task_instance, "task_id", context.get("task_id", "unknown"))
    dag_id = getattr(task_instance, "dag_id", context.get("dag_id", "unknown"))
    run_id = context.get("run_id") or getattr(context.get("dag_run"), "run_id", "unknown")
    exception = context.get("exception", "unknown error")
    return f"Energy pipeline failure | dag={dag_id} task={task_id} run={run_id} | {exception}"


def send_failure_alert(
    context: Mapping[str, Any],
    *,
    webhook_url: str | None = None,
    post: Callable[..., Any] | None = None,
) -> bool:
    """Log every failure and optionally post a Slack/Teams-compatible text payload."""
    message = build_failure_message(context)
    LOGGER.error(message)
    destination = webhook_url if webhook_url is not None else os.getenv("ALERT_WEBHOOK_URL", "")
    if not destination:
        LOGGER.warning("ALERT_WEBHOOK_URL is not configured; failure was logged only")
        return False
    post_request = post or requests.post
    try:
        response = post_request(destination, json={"text": message}, timeout=10)
        response.raise_for_status()
    except requests.RequestException:
        LOGGER.exception("Failure notification could not be delivered")
        return False
    return True
