"""Remediation suggestion engine: enriches anomalies with LLM-powered fixes."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import create_engine, text

from src.llm.rca import analyze_root_cause

logger = logging.getLogger(__name__)


def enrich_anomalies_with_rca(
    anomalies: list[dict[str, Any]],
    metadata_db_url: str | None = None,
) -> list[dict[str, Any]]:
    """Run root cause analysis on all detected anomalies.

    For each anomaly, calls the RCA module (Gemini API or fallback)
    and attaches the analysis results. Optionally updates the metadata DB.

    Args:
        anomalies: List of anomaly dicts from the detector module.
        metadata_db_url: Optional metadata DB URL to store RCA results.

    Returns:
        The same list of anomalies, enriched with RCA fields.
    """
    logger.info("Running root cause analysis on %d anomalies", len(anomalies))

    for anomaly in anomalies:
        try:
            rca_result = analyze_root_cause(anomaly)
            anomaly["rca_root_cause"] = rca_result["root_cause"]
            anomaly["rca_confidence"] = rca_result["confidence"]
            anomaly["rca_remediation"] = rca_result["remediation_rule"]
            anomaly["rca_sql_fix"] = rca_result["sql_fix_template"]

            logger.info(
                "RCA complete for %s on %s.%s (confidence=%.2f)",
                anomaly.get("anomaly_type", "unknown"),
                anomaly.get("table_name", "unknown"),
                anomaly.get("column_name", "unknown"),
                rca_result["confidence"],
            )

        except Exception:
            logger.exception(
                "RCA failed for %s on %s.%s",
                anomaly.get("anomaly_type", "unknown"),
                anomaly.get("table_name", "unknown"),
                anomaly.get("column_name", "unknown"),
            )
            anomaly["rca_root_cause"] = "Analysis failed"
            anomaly["rca_confidence"] = 0.0
            anomaly["rca_remediation"] = "Manual investigation required"
            anomaly["rca_sql_fix"] = ""

    # Update metadata DB with RCA results
    if metadata_db_url and anomalies:
        _update_anomalies_with_rca(metadata_db_url, anomalies)

    return anomalies


def _update_anomalies_with_rca(
    metadata_db_url: str,
    anomalies: list[dict[str, Any]],
) -> None:
    """Update stored anomalies with RCA results.

    Args:
        metadata_db_url: Metadata database connection URL.
        anomalies: Enriched anomaly dicts with RCA fields.
    """
    try:
        engine = create_engine(metadata_db_url)
        with engine.connect() as conn:
            for anomaly in anomalies:
                conn.execute(
                    text(
                        "UPDATE dq_anomalies SET "
                        "rca_root_cause = :root_cause, "
                        "rca_confidence = :confidence, "
                        "rca_remediation = :remediation, "
                        "rca_sql_fix = :sql_fix "
                        "WHERE run_id = :run_id "
                        "AND table_name = :table_name "
                        "AND column_name = :column_name "
                        "AND anomaly_type = :anomaly_type"
                    ),
                    {
                        "root_cause": anomaly.get("rca_root_cause", ""),
                        "confidence": anomaly.get("rca_confidence", 0),
                        "remediation": anomaly.get("rca_remediation", ""),
                        "sql_fix": anomaly.get("rca_sql_fix", ""),
                        "run_id": anomaly.get("run_id", ""),
                        "table_name": anomaly.get("table_name", ""),
                        "column_name": anomaly.get("column_name", ""),
                        "anomaly_type": anomaly.get("anomaly_type", ""),
                    },
                )
            conn.commit()
        engine.dispose()
        logger.info("Updated %d anomalies with RCA results", len(anomalies))
    except Exception:
        logger.exception("Failed to update anomalies with RCA results")


def generate_remediation_report(
    anomalies: list[dict[str, Any]],
) -> str:
    """Generate a human-readable remediation report.

    Args:
        anomalies: List of anomaly dicts enriched with RCA fields.

    Returns:
        Formatted markdown report string.
    """
    if not anomalies:
        return "[OK] No anomalies detected. All data quality checks passed."

    lines: list[str] = [
        "# Data Quality Remediation Report",
        "",
        f"**Total Anomalies**: {len(anomalies)}",
        "",
    ]

    # Group by severity
    critical = [a for a in anomalies if a.get("severity") == "critical"]
    medium = [a for a in anomalies if a.get("severity") == "medium"]
    low = [a for a in anomalies if a.get("severity") == "low"]

    if critical:
        lines.append(f"[CRIT] **Critical**: {len(critical)}")
    if medium:
        lines.append(f"[MED] **Medium**: {len(medium)}")
    if low:
        lines.append(f"[LOW] **Low**: {len(low)}")

    lines.append("")
    lines.append("---")
    lines.append("")

    for i, anomaly in enumerate(anomalies, 1):
        severity_icon = {
            "critical": "[CRIT]",
            "medium": "[MED]",
            "low": "[LOW]",
        }.get(anomaly.get("severity", "low"), "[UNK]")

        lines.extend([
            f"## {i}. {severity_icon} {anomaly.get('anomaly_type', 'Unknown')}",
            "",
            f"**Table**: `{anomaly.get('table_name', 'unknown')}`"
            f" | **Column**: `{anomaly.get('column_name', 'unknown')}`"
            f" | **Severity**: {anomaly.get('severity', 'unknown').upper()}",
            "",
            f"**Description**: {anomaly.get('description', 'N/A')}",
            "",
            f"**Root Cause**: {anomaly.get('rca_root_cause', 'Not analyzed')}",
            "",
            f"**Confidence**: {anomaly.get('rca_confidence', 0):.0%}",
            "",
            f"**Remediation**: {anomaly.get('rca_remediation', 'Manual review required')}",
            "",
        ])

        sql_fix = anomaly.get("rca_sql_fix", "")
        if sql_fix:
            lines.extend([
                "**SQL Fix**:",
                "```sql",
                sql_fix,
                "```",
                "",
            ])

        lines.append("---")
        lines.append("")

    return "\n".join(lines)
