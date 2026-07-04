from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import pandas as pd
from great_expectations.dataset import PandasDataset

EXPECTED_FUEL_TYPES = (
    "BAT",
    "COL",
    "GEO",
    "NG",
    "NUC",
    "OES",
    "OIL",
    "OTH",
    "PS",
    "SNB",
    "SUN",
    "UES",
    "UNK",
    "WAT",
    "WNB",
    "WND",
)
REQUIRED_COLUMNS = (
    "period",
    "respondent",
    "respondent-name",
    "fueltype",
    "type-name",
    "value",
    "value-units",
)


@dataclass(frozen=True)
class QualityCheck:
    expectation: str
    success: bool
    unexpected_count: int


@dataclass(frozen=True)
class ValidationReport:
    success: bool
    record_count: int
    checks: tuple[QualityCheck, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DataQualityError(RuntimeError):
    def __init__(self, report: ValidationReport) -> None:
        failures = [check.expectation for check in report.checks if not check.success]
        super().__init__(f"Raw data failed {len(failures)} quality check(s): {', '.join(failures)}")
        self.report = report


def rows_from_pages(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for page in pages:
        response = page.get("response")
        page_rows = response.get("data") if isinstance(response, dict) else None
        if not isinstance(page_rows, list):
            raise ValueError("Raw page is missing response.data")
        rows.extend(page_rows)
    return rows


def _summarize(expectation: str, result: Any) -> QualityCheck:
    detail = result.get("result", {})
    return QualityCheck(
        expectation=expectation,
        success=bool(result.get("success")),
        unexpected_count=int(detail.get("unexpected_count", 0) or 0),
    )


def validate_raw_pages(
    pages: list[dict[str, Any]], *, raise_on_error: bool = True
) -> ValidationReport:
    """Run a Great Expectations quality gate over untouched EIA page content."""
    rows = rows_from_pages(pages)
    if not rows:
        report = ValidationReport(
            success=False,
            record_count=0,
            checks=(QualityCheck("expect_table_row_count_to_be_between", False, 1),),
        )
        if raise_on_error:
            raise DataQualityError(report)
        return report

    frame = pd.DataFrame(rows)
    missing_columns = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing_columns:
        report = ValidationReport(
            success=False,
            record_count=len(frame),
            checks=tuple(
                QualityCheck(f"expect_column_to_exist:{column}", False, len(frame))
                for column in missing_columns
            ),
        )
        if raise_on_error:
            raise DataQualityError(report)
        return report

    frame["_numeric_value"] = pd.to_numeric(frame["value"], errors="coerce")
    dataset = PandasDataset(frame)
    checks: list[QualityCheck] = []

    row_count = dataset.expect_table_row_count_to_be_between(min_value=1)
    checks.append(_summarize("expect_table_row_count_to_be_between", row_count))

    for column in REQUIRED_COLUMNS:
        result = dataset.expect_column_values_to_not_be_null(column)
        checks.append(_summarize(f"expect_column_values_to_not_be_null:{column}", result))

    checks.extend(
        [
            _summarize(
                "expect_column_values_to_match_regex:period",
                dataset.expect_column_values_to_match_regex("period", r"^\d{4}-\d{2}-\d{2}T\d{2}$"),
            ),
            _summarize(
                "expect_column_values_to_match_regex:respondent",
                dataset.expect_column_values_to_match_regex("respondent", r"^[A-Z0-9-]{2,10}$"),
            ),
            _summarize(
                "expect_column_values_to_be_in_set:fueltype",
                dataset.expect_column_values_to_be_in_set(
                    "fueltype", value_set=list(EXPECTED_FUEL_TYPES)
                ),
            ),
            _summarize(
                "expect_column_values_to_be_in_set:value-units",
                dataset.expect_column_values_to_be_in_set(
                    "value-units", value_set=["megawatthours"]
                ),
            ),
            _summarize(
                "expect_column_values_to_not_be_null:numeric_value",
                dataset.expect_column_values_to_not_be_null("_numeric_value"),
            ),
            _summarize(
                "expect_column_values_to_be_between:numeric_value",
                dataset.expect_column_values_to_be_between(
                    "_numeric_value", min_value=-1_000_000, max_value=10_000_000
                ),
            ),
            _summarize(
                "expect_compound_columns_to_be_unique:natural_key",
                dataset.expect_compound_columns_to_be_unique(["period", "respondent", "fueltype"]),
            ),
        ]
    )

    report = ValidationReport(
        success=all(check.success for check in checks),
        record_count=len(frame),
        checks=tuple(checks),
    )
    if raise_on_error and not report.success:
        raise DataQualityError(report)
    return report
