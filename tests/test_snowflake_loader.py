from __future__ import annotations

import pytest

from energy_pipeline.snowflake_loader import _identifier, load_pages_to_snowflake


class FakeCursor:
    def __init__(self) -> None:
        self.statements: list[str] = []
        self.records: list[tuple] = []
        self.closed = False

    def execute(self, statement: str, *_args) -> FakeCursor:
        self.statements.append(" ".join(statement.split()))
        return self

    def executemany(self, statement: str, records: list[tuple]) -> None:
        self.statements.append(" ".join(statement.split()))
        self.records = records

    def fetchone(self) -> tuple[int]:
        return (len(self.records),)

    def close(self) -> None:
        self.closed = True


class FakeConnection:
    def __init__(self) -> None:
        self.fake_cursor = FakeCursor()
        self.committed = False
        self.rolled_back = False

    def cursor(self) -> FakeCursor:
        return self.fake_cursor

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True


def test_snowflake_loader_merges_validated_rows(valid_page: dict) -> None:
    connection = FakeConnection()

    result = load_pages_to_snowflake([valid_page], "manifest/test.json", connection=connection)

    statements = "\n".join(connection.fake_cursor.statements)
    assert result.rows_in_batch == 2
    assert result.rows_in_table == 2
    assert "DELETE FROM ENERGY_GENERATION" in statements
    assert "INSERT INTO ENERGY_GENERATION SELECT * FROM INCOMING_ENERGY" in statements
    assert connection.committed is True
    assert connection.rolled_back is False
    assert connection.fake_cursor.closed is True


def test_snowflake_identifier_rejects_injection() -> None:
    assert _identifier("raw_data") == '"RAW_DATA"'
    with pytest.raises(ValueError, match="Unsafe Snowflake identifier"):
        _identifier("RAW; DROP TABLE ENERGY_GENERATION")
