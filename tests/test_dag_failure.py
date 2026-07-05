from __future__ import annotations

import requests
from airflow.exceptions import AirflowFailException

from energy_pipeline.alerts import send_failure_alert
from energy_pipeline.quality import DataQualityError, QualityCheck, ValidationReport


class GoodResponse:
    def raise_for_status(self) -> None:
        return None


def test_quality_failure_halts_downstream_and_alerts(monkeypatch) -> None:
    import dags.eia_energy_pipeline as dag_module

    report = ValidationReport(
        success=False,
        record_count=1,
        checks=(QualityCheck("expect_valid_period", False, 1),),
    )

    def fail_validation(*_args, **_kwargs):
        raise DataQualityError(report)

    delivered: list[dict] = []

    def fake_post(_url, *, json, timeout):
        delivered.append({"json": json, "timeout": timeout})
        return GoodResponse()

    monkeypatch.setattr(dag_module, "validate_lake_object", fail_validation)
    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://alerts.example.test/hook")

    validation_task = dag_module.dag.get_task("validate")
    load_task = dag_module.dag.get_task("load_raw")

    try:
        validation_task.python_callable("manifest.json")
    except AirflowFailException as exc:
        assert "quality check" in str(exc)
        context = {
            "dag_id": dag_module.dag.dag_id,
            "task_id": validation_task.task_id,
            "run_id": "test_quality_failure",
            "exception": exc,
        }
        assert validation_task.on_failure_callback is send_failure_alert
        validation_task.on_failure_callback(context)
    else:
        raise AssertionError("The validation task should fail on invalid raw data")

    assert load_task.trigger_rule == "all_success"
    assert load_task in validation_task.downstream_list
    assert len(delivered) == 1
    assert "task=validate" in delivered[0]["json"]["text"]
