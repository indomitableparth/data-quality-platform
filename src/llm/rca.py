"""Root Cause Analysis (RCA) using OpenRouter AI or Google Gemini."""
from __future__ import annotations

import json
import logging
import os
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# Fallback RCA templates when Gemini API is unavailable
FALLBACK_RCA: dict[str, dict[str, str]] = {
    "null_spike": {
        "root_cause": "Upstream data pipeline may have missing fields due to schema changes or ETL failures. "
                      "Application-level bugs (e.g., optional fields not enforced) can also cause NULL spikes.",
        "confidence": "0.75",
        "remediation_rule": "Add NOT NULL constraints where business logic requires values. "
                           "Implement data validation at ingestion layer.",
    },
    "duplicate_surge": {
        "root_cause": "Likely caused by duplicate event processing (at-least-once delivery), "
                      "missing deduplication logic in ETL, or replay of historical data loads.",
        "confidence": "0.70",
        "remediation_rule": "Implement idempotent upserts using unique constraints. "
                           "Add deduplication step in the ETL pipeline.",
    },
    "fk_violation": {
        "root_cause": "Orphaned records suggest parent records were deleted without cascading, "
                      "or child records were inserted before parent records in a race condition.",
        "confidence": "0.80",
        "remediation_rule": "Add foreign key constraints with ON DELETE CASCADE or RESTRICT. "
                           "Ensure referential integrity at the application layer.",
    },
    "range_breach": {
        "root_cause": "Negative values in price/quantity columns typically indicate "
                      "data entry errors, refund records mixed with regular orders, or "
                      "sign-convention issues in upstream systems.",
        "confidence": "0.85",
        "remediation_rule": "Add CHECK constraints (e.g., price >= 0). "
                           "Implement input validation at the application layer.",
    },
    "future_timestamp": {
        "root_cause": "Future dates may result from timezone conversion errors, "
                      "placeholder dates used for pending operations, or clock skew "
                      "between distributed systems.",
        "confidence": "0.70",
        "remediation_rule": "Standardize all timestamps to UTC. Add CHECK constraints "
                           "to prevent future dates where inappropriate.",
    },
    "stale_timestamp": {
        "root_cause": "Data pipeline may have stopped running, upstream source may be "
                      "experiencing downtime, or the ETL job schedule may have been modified.",
        "confidence": "0.65",
        "remediation_rule": "Set up monitoring alerts for data freshness SLAs. "
                           "Implement retry logic in data pipelines.",
    },
    "schema_drift": {
        "root_cause": "Schema changes in the source system were not propagated to downstream "
                      "consumers. May be caused by uncoordinated DDL changes or migration scripts.",
        "confidence": "0.80",
        "remediation_rule": "Implement schema registry and version control for database schemas. "
                           "Use schema evolution tools (e.g., Alembic, Flyway).",
    },
    "row_count_drop": {
        "root_cause": "Data may have been accidentally deleted, truncated, or filtered out. "
                      "Could also indicate a partition drop or an incomplete data load.",
        "confidence": "0.75",
        "remediation_rule": "Implement soft deletes instead of hard deletes. "
                           "Add row count monitoring with alerting thresholds.",
    },
    "format_breach": {
        "root_cause": "Invalid format values suggest missing input validation or data imported "
                      "from external sources without sanitization.",
        "confidence": "0.70",
        "remediation_rule": "Add format validation constraints at database and application levels. "
                           "Sanitize imported data during ETL.",
    },
    "zero_variance": {
        "root_cause": "A column with all identical values may indicate a default value issue, "
                      "a broken data pipeline writing constants, or a test environment artifact.",
        "confidence": "0.60",
        "remediation_rule": "Investigate the data pipeline for the affected column. "
                           "Verify that the source system is providing varied data.",
    },
    "cardinality_shift": {
        "root_cause": "Changes in distinct value counts may indicate new categories in source data, "
                      "encoding changes, or data quality degradation.",
        "confidence": "0.55",
        "remediation_rule": "Monitor cardinality trends and set up alerts for significant changes. "
                           "Validate new categories against a controlled vocabulary.",
    },
    "numeric_outlier": {
        "root_cause": "Statistical outliers may indicate data entry errors, legitimate but "
                      "extreme values, or unit conversion issues.",
        "confidence": "0.60",
        "remediation_rule": "Implement range checks with configurable thresholds. "
                           "Flag outliers for human review rather than auto-correction.",
    },
    "data_volume_drift": {
        "root_cause": "Significant changes in data volume may indicate upstream pipeline issues, "
                      "batch processing failures, or seasonal variations.",
        "confidence": "0.55",
        "remediation_rule": "Set up data volume monitoring with dynamic thresholds. "
                           "Investigate pipeline health when drift is detected.",
    },
}


def _build_prompt(anomaly: dict[str, Any]) -> str:
    """Build a Gemini prompt from anomaly context.

    Args:
        anomaly: Anomaly dict from the detector.

    Returns:
        Formatted prompt string for the LLM.
    """
    return f"""You are a senior data engineer performing root cause analysis on a data quality anomaly.

Analyze the following anomaly and provide:
1. A root cause explanation (2-3 sentences)
2. A confidence score (0.0 to 1.0)
3. A plain-English remediation rule
4. A SQL fix template that could address the issue

Anomaly Details:
- Type: {anomaly.get('anomaly_type', 'unknown')}
- Table: {anomaly.get('table_name', 'unknown')}
- Column: {anomaly.get('column_name', 'unknown')}
- Severity: {anomaly.get('severity', 'unknown')}
- Description: {anomaly.get('description', 'No description')}
- Current Metric Value: {anomaly.get('metric_value', 'N/A')}
- Historical Average: {anomaly.get('historical_average', 'N/A')}
- SQL Check Query: {anomaly.get('sql_check_query', 'N/A')}

Respond in valid JSON with these exact keys:
{{
    "root_cause": "...",
    "confidence": 0.XX,
    "remediation_rule": "...",
    "sql_fix_template": "..."
}}"""


def _fallback_rca(anomaly: dict[str, Any]) -> dict[str, Any]:
    """Generate a deterministic RCA when Gemini API is unavailable.

    Args:
        anomaly: Anomaly dict from the detector.

    Returns:
        RCA result dict with root_cause, confidence, remediation_rule, sql_fix_template.
    """
    anomaly_type = anomaly.get("anomaly_type", "unknown")
    fallback = FALLBACK_RCA.get(anomaly_type, {
        "root_cause": f"Anomaly of type '{anomaly_type}' detected. "
                      "Further investigation is needed to determine the root cause.",
        "confidence": "0.50",
        "remediation_rule": "Review the affected data and investigate upstream data sources.",
    })

    table = anomaly.get("table_name", "table")
    column = anomaly.get("column_name", "column")

    # Generate a reasonable SQL fix template based on anomaly type
    sql_fixes: dict[str, str] = {
        "null_spike": f"UPDATE {table} SET {column} = 'UNKNOWN' WHERE {column} IS NULL;",
        "duplicate_surge": (
            f"DELETE FROM {table} WHERE id NOT IN "
            f"(SELECT MIN(id) FROM {table} GROUP BY {column});"
        ),
        "fk_violation": (
            f"DELETE FROM {table} WHERE {column} NOT IN "
            f"(SELECT id FROM customers) AND {column} IS NOT NULL;"
        ),
        "range_breach": f"UPDATE {table} SET {column} = ABS({column}) WHERE {column} < 0;",
        "future_timestamp": f"UPDATE {table} SET {column} = NOW() WHERE {column} > NOW();",
        "stale_timestamp": f"-- Investigate pipeline: SELECT MAX({column}) FROM {table};",
        "format_breach": (
            f"UPDATE {table} SET {column} = NULL WHERE {column} IS NOT NULL "
            f"AND {column} !~ '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{{2,}}$';"
        ),
        "zero_variance": f"-- Investigate: SELECT DISTINCT {column} FROM {table};",
        "row_count_drop": f"-- Investigate: SELECT COUNT(*) FROM {table};",
    }

    return {
        "root_cause": fallback["root_cause"],
        "confidence": float(fallback["confidence"]),
        "remediation_rule": fallback["remediation_rule"],
        "sql_fix_template": sql_fixes.get(
            anomaly_type,
            f"-- Review data: SELECT * FROM {table} WHERE {column} IS NOT NULL LIMIT 100;",
        ),
    }


def _openrouter_rca(anomaly: dict[str, Any]) -> dict[str, Any]:
    """Call OpenRouter API for intelligent RCA.

    Args:
        anomaly: Anomaly dict from the detector module.

    Returns:
        Dict with keys: root_cause, confidence, remediation_rule, sql_fix_template.
    """
    api_key = os.getenv("OPENROUTER_API_KEY", "")
    model = os.getenv("OPENROUTER_MODEL", "openrouter/free")

    prompt = _build_prompt(anomaly)

    try:
        response = httpx.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
                "max_tokens": 512,
            },
            timeout=60,
        )
        response.raise_for_status()
        body = response.json()
        content = body["choices"][0]["message"]["content"]
        if not content:
            raise ValueError("OpenRouter returned null content")
        content = content.strip()

        # Handle markdown code blocks
        if content.startswith("```"):
            lines = content.split("\n")
            content = "\n".join(lines[1:-1])

        result = json.loads(content)

        return {
            "root_cause": result.get("root_cause", "Unknown"),
            "confidence": float(result.get("confidence", 0.5)),
            "remediation_rule": result.get("remediation_rule", "Review manually"),
            "sql_fix_template": result.get("sql_fix_template", ""),
        }

    except Exception:
        logger.exception("OpenRouter API call failed, using fallback RCA")
        return _fallback_rca(anomaly)


def analyze_root_cause(anomaly: dict[str, Any]) -> dict[str, Any]:
    """Perform root cause analysis on a detected anomaly.

    Priority: OpenRouter API > Google Gemini API > deterministic fallback.

    Args:
        anomaly: Anomaly dict from the detector module.

    Returns:
        Dict with keys: root_cause, confidence, remediation_rule, sql_fix_template.
    """
    # Priority 1: OpenRouter
    openrouter_key = os.getenv("OPENROUTER_API_KEY", "")
    if openrouter_key:
        return _openrouter_rca(anomaly)

    # Priority 2: Google Gemini
    gemini_key = os.getenv("GEMINI_API_KEY", "")
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

    if not gemini_key or gemini_key == "your-gemini-api-key-here":
        logger.info(
            "No LLM API key configured, using fallback RCA for %s",
            anomaly.get("anomaly_type", "unknown"),
        )
        return _fallback_rca(anomaly)

    try:
        import google.generativeai as genai

        genai.configure(api_key=gemini_key)
        model = genai.GenerativeModel(gemini_model)

        prompt = _build_prompt(anomaly)
        response = model.generate_content(prompt)

        # Parse JSON response
        response_text = response.text.strip()
        # Handle markdown code blocks
        if response_text.startswith("```"):
            lines = response_text.split("\n")
            response_text = "\n".join(lines[1:-1])

        result = json.loads(response_text)

        return {
            "root_cause": result.get("root_cause", "Unknown"),
            "confidence": float(result.get("confidence", 0.5)),
            "remediation_rule": result.get("remediation_rule", "Review manually"),
            "sql_fix_template": result.get("sql_fix_template", ""),
        }

    except ImportError:
        logger.warning("google-generativeai not installed, using fallback RCA")
        return _fallback_rca(anomaly)
    except json.JSONDecodeError:
        logger.warning("Failed to parse Gemini response as JSON, using fallback RCA")
        return _fallback_rca(anomaly)
    except Exception:
        logger.exception("Gemini API call failed, using fallback RCA")
        return _fallback_rca(anomaly)
