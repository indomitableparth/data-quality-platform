"""Unit tests for the AWS Lambda deployment handler."""
from __future__ import annotations

import json
import os
from unittest.mock import MagicMock, patch

import boto3
import pytest
from moto import mock_aws

from src.deployment.handler import handler


@pytest.fixture
def aws_credentials():
    """Mocked AWS Credentials for moto."""
    os.environ["AWS_ACCESS_KEY_ID"] = "testing"
    os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
    os.environ["AWS_SECURITY_TOKEN"] = "testing"
    os.environ["AWS_SESSION_TOKEN"] = "testing"
    os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
    # Remove AWS_ENDPOINT_URL if set in .env to prevent connection attempts to LocalStack
    os.environ.pop("AWS_ENDPOINT_URL", None)


@mock_aws
def test_lambda_handler_success(aws_credentials):
    """Test Lambda handler end-to-end with mocked S3 and engine."""
    # Create mock S3 bucket
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket="dq-results")

    # Mock the profiling and anomaly detection processes
    with patch("src.profiler.engine.run_profiling") as mock_run, \
         patch("src.anomalies.detector.detect_anomalies") as mock_detect, \
         patch("src.llm.remediator.enrich_anomalies_with_rca") as mock_rca:
        
        mock_run.return_value = {
            "run_id": "lambda-run-123",
            "run_at": "2026-07-02T12:00:00Z",
            "db_type": "postgresql",
            "tables_profiled": 1,
            "table_summaries": {
                "customers": {"overall_score": 95.0, "total_issues": 0}
            },
            "reports": [{"dimension": "completeness", "table": "customers", "column": "id", "score": 100.0, "issues": []}]
        }
        mock_detect.return_value = []
        
        event = {
            "db_url": "postgresql://test:test@localhost:5432/test",
            "bucket": "dq-results",
            "skip_rca": True
        }
        
        response = handler(event, None)
        assert response["statusCode"] == 200
        
        body = json.loads(response["body"])
        assert body["run_id"] == "lambda-run-123"
        assert body["tables_profiled"] == 1
        assert len(body["s3_keys"]) == 1
        
        # Verify object was written to S3
        obj = s3.get_object(Bucket="dq-results", Key=body["s3_keys"][0])
        data = json.loads(obj["Body"].read().decode("utf-8"))
        assert data["table_name"] == "customers"
        assert data["summary"]["overall_score"] == 95.0
