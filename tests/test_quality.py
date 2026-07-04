from __future__ import annotations

import pytest

from energy_pipeline.quality import DataQualityError, validate_raw_pages


def test_valid_raw_page_passes_all_expectations(valid_page: dict) -> None:
    report = validate_raw_pages([valid_page])

    assert report.success is True
    assert report.record_count == 2
    assert all(check.success for check in report.checks)


@pytest.mark.parametrize(
    ("field", "bad_value", "failed_expectation"),
    [
        ("period", "01/01/2025 00:00", "match_regex:period"),
        ("fueltype", "MAGIC", "be_in_set:fueltype"),
        ("value", "not-a-number", "not_be_null:numeric_value"),
        ("value", "999999999", "be_between:numeric_value"),
    ],
)
def test_invalid_raw_values_fail_the_quality_gate(
    copy_page, field: str, bad_value: str, failed_expectation: str
) -> None:
    page = copy_page()
    page["response"]["data"][0][field] = bad_value

    with pytest.raises(DataQualityError) as error:
        validate_raw_pages([page])

    failures = [check.expectation for check in error.value.report.checks if not check.success]
    assert any(failed_expectation in failure for failure in failures)


def test_duplicate_natural_key_fails(copy_page) -> None:
    page = copy_page()
    page["response"]["data"].append(page["response"]["data"][0].copy())

    with pytest.raises(DataQualityError) as error:
        validate_raw_pages([page])

    assert "expect_compound_columns_to_be_unique:natural_key" in str(error.value)
