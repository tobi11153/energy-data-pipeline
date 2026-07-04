from __future__ import annotations

import copy
import os

import pytest

os.environ.setdefault("AIRFLOW__LOGGING__BASE_LOG_FOLDER", "/tmp/airflow/logs")
os.environ.setdefault(
    "AIRFLOW__LOGGING__DAG_PROCESSOR_MANAGER_LOG_LOCATION",
    "/tmp/airflow/logs/dag_processor_manager/dag_processor_manager.log",
)


@pytest.fixture
def valid_page() -> dict:
    return {
        "response": {
            "total": "2",
            "dateFormat": 'YYYY-MM-DD"T"HH24',
            "frequency": "hourly",
            "data": [
                {
                    "period": "2025-01-01T00",
                    "respondent": "CISO",
                    "respondent-name": "California Independent System Operator",
                    "fueltype": "NG",
                    "type-name": "Natural Gas",
                    "value": "6454",
                    "value-units": "megawatthours",
                },
                {
                    "period": "2025-01-01T00",
                    "respondent": "CISO",
                    "respondent-name": "California Independent System Operator",
                    "fueltype": "SUN",
                    "type-name": "Solar",
                    "value": "1200",
                    "value-units": "megawatthours",
                },
            ],
        },
        "request": {"command": "/v2/electricity/rto/fuel-type-data/data/"},
        "apiVersion": "2.1.13",
    }


@pytest.fixture
def copy_page(valid_page: dict):
    def factory() -> dict:
        return copy.deepcopy(valid_page)

    return factory
