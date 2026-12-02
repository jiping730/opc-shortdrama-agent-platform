"""Opt-in S3-compatible object-store evidence for O5."""

from __future__ import annotations

import hashlib
import os

import pytest

from agent_platform.artifact_storage import S3ArtifactStore


@pytest.mark.integration
def test_minio_put_get_and_content_hash() -> None:
    endpoint = os.getenv("S3_TEST_ENDPOINT_URL")
    bucket = os.getenv("S3_TEST_BUCKET")
    access_key = os.getenv("S3_TEST_ACCESS_KEY")
    secret_key = os.getenv("S3_TEST_SECRET_KEY")
    if not endpoint or not bucket or not access_key or not secret_key:
        pytest.skip(
            "S3_TEST_ENDPOINT_URL, S3_TEST_BUCKET, S3_TEST_ACCESS_KEY and "
            "S3_TEST_SECRET_KEY are not configured"
        )
    boto3 = pytest.importorskip("boto3")
    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
    )
    store = S3ArtifactStore(bucket=bucket, prefix="o5-integration", client=client)
    content = '{"o5": "minio"}'
    artifact_id = "integration-s3-artifact"
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    store.put(artifact_id, content)
    assert store.get(artifact_id) == content
    assert store.verify(artifact_id, digest)
