from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

import boto3


@dataclass(frozen=True)
class RawObject:
    key: str
    sha256: str
    record_count: int


@dataclass(frozen=True)
class ExtractionManifest:
    source: str
    interval_start: str
    interval_end: str
    extracted_at: str
    objects: tuple[RawObject, ...]

    @property
    def total_records(self) -> int:
        return sum(item.record_count for item in self.objects)

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["total_records"] = self.total_records
        return result

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> ExtractionManifest:
        return cls(
            source=value["source"],
            interval_start=value["interval_start"],
            interval_end=value["interval_end"],
            extracted_at=value["extracted_at"],
            objects=tuple(RawObject(**item) for item in value["objects"]),
        )


class S3RawStore:
    def __init__(
        self,
        bucket: str,
        *,
        endpoint_url: str | None = None,
        region_name: str = "us-east-1",
        client: Any | None = None,
    ) -> None:
        self.bucket = bucket
        self.client = client or boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=region_name,
        )

    def ensure_bucket(self) -> None:
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except Exception as exc:
            error_code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            if error_code not in {"404", "NoSuchBucket", "NotFound"}:
                raise
            self.client.create_bucket(Bucket=self.bucket)

    def put_bytes(self, key: str, body: bytes, *, content_type: str) -> None:
        put_args: dict[str, Any] = dict(
            Bucket=self.bucket,
            Key=key,
            Body=body,
            ContentType=content_type,
        )
        if self._is_aws_endpoint():
            put_args["ServerSideEncryption"] = "AES256"
        self.client.put_object(**put_args)

    def _is_aws_endpoint(self) -> bool:
        host = getattr(getattr(self.client, "meta", None), "endpoint_url", "") or ""
        return "amazonaws.com" in host

    def put_json(self, key: str, value: dict[str, Any]) -> bytes:
        body = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        put_args: dict[str, Any] = {
            "Bucket": self.bucket,
            "Key": key,
            "Body": body,
            "ContentType": "application/json",
        }
        if self._is_aws_endpoint():
            put_args["ServerSideEncryption"] = "AES256"
        self.client.put_object(**put_args)
        return body

    def get_json(self, key: str) -> dict[str, Any]:
        result = self.client.get_object(Bucket=self.bucket, Key=key)
        return json.loads(result["Body"].read())

    def land_pages(
        self,
        pages: list[dict[str, Any]],
        start: datetime,
        end: datetime,
    ) -> str:
        """Write raw pages and a manifest using deterministic keys for safe retries."""
        interval_id = f"{self._stamp(start)}_{self._stamp(end)}"
        prefix = f"raw/eia/fuel-type-data/interval={interval_id}"
        raw_objects: list[RawObject] = []

        for page_number, payload in enumerate(pages, start=1):
            key = f"{prefix}/page={page_number:05d}.json"
            body = self.put_json(key, payload)
            rows = payload.get("response", {}).get("data", [])
            raw_objects.append(
                RawObject(
                    key=key,
                    sha256=hashlib.sha256(body).hexdigest(),
                    record_count=len(rows),
                )
            )

        manifest = ExtractionManifest(
            source="eia-electricity-rto-fuel-type-data",
            interval_start=start.astimezone(UTC).isoformat(),
            interval_end=end.astimezone(UTC).isoformat(),
            extracted_at=datetime.now(UTC).isoformat(),
            objects=tuple(raw_objects),
        )
        manifest_key = f"manifests/eia/fuel-type-data/interval={interval_id}.json"
        self.put_json(manifest_key, manifest.to_dict())
        return manifest_key

    def read_manifest(self, key: str) -> ExtractionManifest:
        return ExtractionManifest.from_dict(self.get_json(key))

    def read_manifest_pages(self, key: str) -> list[dict[str, Any]]:
        manifest = self.read_manifest(key)
        return [self.get_json(item.key) for item in manifest.objects]

    @staticmethod
    def _stamp(value: datetime) -> str:
        return value.astimezone(UTC).strftime("%Y%m%dT%H%MZ")
