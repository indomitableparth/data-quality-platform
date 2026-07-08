"""AWS Lambda handler for scheduled data quality profiling runs.

Receives S3 events, runs profilers, and writes results to
s3://dq-results/{date}/{table}.json using boto3.

Uses localstack-compatible configuration when AWS_ENDPOINT_URL is set.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any

import boto3
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))


def _get_s3_client() -> Any:
    """Create an S3 client, optionally pointing to LocalStack."""
    endpoint_url = os.getenv("AWS_ENDPOINT_URL")

    kwargs: dict[str, Any] = {
        "service_name": "s3",
        "region_name": os.getenv("AWS_DEFAULT_REGION", "us-east-1"),
        "aws_access_key_id": os.getenv("AWS_ACCESS_KEY_ID", "test"),
        "aws_secret_access_key": os.getenv("AWS_SECRET_ACCESS_KEY", "test"),
    }

    if endpoint_url:
        kwargs["endpoint_url"] = endpoint_url

    return boto3.client(**kwargs)


def _ensure_bucket_exists(s3_client: Any, bucket_name: str) -> None:
    """Create the S3 bucket if it doesn't exist."""
    try:
        s3_client.head_bucket(Bucket=bucket_name)
    except Exception:
        try:
            s3_client.create_bucket(Bucket=bucket_name)
            logger.info("Created S3 bucket: %s", bucket_name)
        except Exception:
            logger.debug("Bucket %s may already exist", bucket_name)


def _write_results_to_s3(
    s3_client: Any,
    bucket_name: str,
    profiling_result: dict[str, Any],
    anomalies: list[dict[str, Any]],
) -> list[str]:
    """Write profiling results to S3 as JSON files.

    Files are organized as: s3://bucket/{date}/{table}.json

    Args:
        s3_client: Boto3 S3 client.
        bucket_name: Target S3 bucket.
        profiling_result: Output from the profiling engine.
        anomalies: List of detected anomalies.

    Returns:
        List of S3 keys written.
    """
    date_str = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")
    keys_written: list[str] = []

    for table_name, summary in profiling_result.get("table_summaries", {}).items():
        # Collect reports for this table
        table_reports = [
            r for r in profiling_result.get("reports", [])
            if r.get("table") == table_name
        ]
        table_anomalies = [
            a for a in anomalies
            if a.get("table_name") == table_name
        ]

        result_doc: dict[str, Any] = {
            "run_id": profiling_result["run_id"],
            "run_at": profiling_result["run_at"],
            "table_name": table_name,
            "summary": summary,
            "reports": table_reports,
            "anomalies": table_anomalies,
        }

        key = f"{date_str}/{table_name}.json"
        s3_client.put_object(
            Bucket=bucket_name,
            Key=key,
            Body=json.dumps(result_doc, indent=2, default=str),
            ContentType="application/json",
        )
        keys_written.append(key)
        logger.info("Wrote results to s3://%s/%s", bucket_name, key)

    return keys_written


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Lambda entry point for scheduled profiling.

    Receives an event (S3 trigger or scheduled), runs the profiling
    pipeline, and writes results to S3.

    Args:
        event: Lambda event dict (may contain S3 event data or custom config).
        context: Lambda context object (unused).

    Returns:
        Response dict with status and results summary.
    """
    from src.anomalies.detector import detect_anomalies
    from src.llm.remediator import enrich_anomalies_with_rca
    from src.profiler.engine import run_profiling

    logger.info("Lambda handler invoked with event: %s", json.dumps(event, default=str))

    # Extract configuration from event or environment
    db_url = event.get("db_url", os.getenv("TARGET_DB_URL", ""))
    metadata_db_url = event.get("metadata_db_url", os.getenv("METADATA_DB_URL", db_url))
    bucket_name = event.get("bucket", os.getenv("S3_BUCKET", "dq-results"))
    tables = event.get("tables")
    skip_rca = event.get("skip_rca", False)

    if not db_url:
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "No database URL provided"}),
        }

    try:
        # Step 1: Run profiling
        logger.info("Running profiling on %s", db_url)
        profiling_result = run_profiling(
            db_url=db_url,
            metadata_db_url=metadata_db_url,
            tables=tables,
        )

        # Step 2: Detect anomalies
        logger.info("Detecting anomalies...")
        anomalies = detect_anomalies(
            profiling_result=profiling_result,
            db_url=db_url,
            metadata_db_url=metadata_db_url,
        )

        # Step 3: RCA (optional)
        if not skip_rca and anomalies:
            logger.info("Running RCA...")
            anomalies = enrich_anomalies_with_rca(
                anomalies=anomalies,
                metadata_db_url=metadata_db_url,
            )

        # Step 4: Write to S3
        logger.info("Writing results to S3...")
        s3_client = _get_s3_client()
        _ensure_bucket_exists(s3_client, bucket_name)
        keys = _write_results_to_s3(s3_client, bucket_name, profiling_result, anomalies)

        response_body: dict[str, Any] = {
            "run_id": profiling_result["run_id"],
            "tables_profiled": profiling_result["tables_profiled"],
            "anomalies_detected": len(anomalies),
            "s3_keys": keys,
            "bucket": bucket_name,
        }

        logger.info("Lambda execution complete: %s", json.dumps(response_body, default=str))

        return {
            "statusCode": 200,
            "body": json.dumps(response_body, default=str),
        }

    except Exception as e:
        logger.exception("Lambda execution failed")
        return {
            "statusCode": 500,
            "body": json.dumps({"error": str(e)}),
        }
