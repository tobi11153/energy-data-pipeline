from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any

from energy_pipeline.storage import S3RawStore


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put_object(self, *, Key: str, Body: bytes, **_: Any) -> None:
        self.objects[Key] = Body

    def get_object(self, *, Key: str, **_: Any) -> dict[str, io.BytesIO]:
        return {"Body": io.BytesIO(self.objects[Key])}


def test_landing_preserves_pages_and_uses_deterministic_keys(valid_page: dict) -> None:
    client = FakeS3()
    store = S3RawStore("raw", client=client)
    start = datetime(2025, 1, 1, tzinfo=UTC)
    end = datetime(2025, 1, 2, tzinfo=UTC)

    first_key = store.land_pages([valid_page], start, end)
    second_key = store.land_pages([valid_page], start, end)

    assert first_key == second_key
    assert store.read_manifest_pages(first_key) == [valid_page]
    manifest = store.read_manifest(first_key)
    assert manifest.total_records == 2
    assert manifest.objects[0].key.endswith("page=00001.json")
