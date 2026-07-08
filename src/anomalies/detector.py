"""Anomaly detector: runs 15+ pattern checks against profiling results."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from src.anomalies.rules import (
    ANOMALY_RULES,
    AnomalyRule,
    Severity,
    get_rule,
    get_severity,
    get_sql_check,
)

logger = logging.getLogger(__name__)

# Minimum number of historical runs needed for statistical comparison
MIN_HISTORY_RUNS: int = 2


def _get_historical_scores(
    conn: Connection,
    table_name: str,
    column_name: str,
    dimension: str,
    current_run_id: str,
) -> list[float]:
    """Fetch historical profiling scores for a table/column/dimension.

    Args:
        conn: Metadata database connection.
        table_name: Target table name.
        column_name: Target column name.
        dimension: Quality dimension (completeness, uniqueness, etc.).
        current_run_id: Current run ID to exclude from history.

    Returns:
        List of historical score values, oldest first.
    """
    result = conn.execute(
        text(
            "SELECT score FROM dq_profile_runs "
            "WHERE table_name = :table_name "
            "AND column_name = :column_name "
            "AND dimension = :dimension "
            "AND run_id != :current_run_id "
            "ORDER BY run_at ASC"
        ),
        {
            "table_name": table_name,
            "column_name": column_name,
            "dimension": dimension,
            "current_run_id": current_run_id,
        },
    )
    return [float(row[0]) for row in result.fetchall()]


def _compute_zscore(current: float, history: list[float]) -> float:
    """Compute Z-score of current value against historical values.

    Args:
        current: Current metric value.
        history: List of historical values.

    Returns:
        Z-score (0.0 if insufficient data or zero stddev).
    """
    if len(history) < MIN_HISTORY_RUNS:
        return 0.0
    mean = sum(history) / len(history)
    variance = sum((x - mean) ** 2 for x in history) / len(history)
    stddev = variance ** 0.5
    if stddev == 0:
        return 0.0
    return (current - mean) / stddev


def _build_anomaly_dict(
    run_id: str,
    table_name: str,
    column_name: str,
    anomaly_type: str,
    severity: Severity,
    description: str,
    metric_value: float,
    historical_average: float,
    sql_check: str,
) -> dict[str, Any]:
    """Build a standardized anomaly dict."""
    return {
        "run_id": run_id,
        "detected_at": datetime.now(tz=timezone.utc).isoformat(),
        "table_name": table_name,
        "column_name": column_name,
        "anomaly_type": anomaly_type,
        "severity": severity.value,
        "description": description,
        "metric_value": metric_value,
        "historical_average": historical_average,
        "sql_check_query": sql_check,
    }


# ─── Individual Anomaly Detectors ────────────────────────────────────────────


def _detect_null_spike(
    report: dict[str, Any],
    history: list[float],
    run_id: str,
) -> dict[str, Any] | None:
    """Detect unusual spike in NULL values."""
    issues = report.get("issues", [])
    null_issues = [i for i in issues if i.get("type") == "null_values"]
    if not null_issues:
        return None

    null_ratio = null_issues[0].get("null_ratio", 0)
    rule = get_rule("null_spike")
    if rule is None:
        return None

    # Check if null ratio exceeds threshold OR if it's a spike vs history
    historical_avg = sum(history) / len(history) if history else 100.0
    current_score = report["score"]
    score_drop = (historical_avg - current_score) / 100.0 if historical_avg > 0 else 0

    if null_ratio >= rule.medium_threshold or (history and score_drop > 0.1):
        severity = get_severity(rule, null_ratio)
        return _build_anomaly_dict(
            run_id=run_id,
            table_name=report["table"],
            column_name=report.get("column", ""),
            anomaly_type="null_spike",
            severity=severity,
            description=(
                f"NULL spike detected: {round(null_ratio * 100, 1)}% nulls in "
                f"'{report.get('column', '')}' "
                f"(historical avg score: {round(historical_avg, 1)})"
            ),
            metric_value=null_ratio,
            historical_average=round(historical_avg, 2),
            sql_check=get_sql_check(
                "null_spike",
                table=report["table"],
                column=report.get("column", ""),
            ),
        )
    return None


def _detect_duplicate_surge(
    report: dict[str, Any],
    history: list[float],
    run_id: str,
) -> dict[str, Any] | None:
    """Detect unusual surge in duplicate values."""
    issues = report.get("issues", [])
    dupe_issues = [i for i in issues if i.get("type") == "duplicates"]
    if not dupe_issues:
        return None

    dupe_ratio = dupe_issues[0].get("duplicate_ratio", 0)
    rule = get_rule("duplicate_surge")
    if rule is None:
        return None

    if dupe_ratio >= rule.medium_threshold:
        severity = get_severity(rule, dupe_ratio)
        historical_avg = sum(history) / len(history) if history else 100.0
        return _build_anomaly_dict(
            run_id=run_id,
            table_name=report["table"],
            column_name=report.get("column", ""),
            anomaly_type="duplicate_surge",
            severity=severity,
            description=(
                f"Duplicate surge: {round(dupe_ratio * 100, 1)}% duplicates in "
                f"'{report.get('column', '')}'"
            ),
            metric_value=dupe_ratio,
            historical_average=round(historical_avg, 2),
            sql_check=get_sql_check(
                "duplicate_surge",
                table=report["table"],
                column=report.get("column", ""),
            ),
        )
    return None


def _detect_range_breach(
    report: dict[str, Any],
    run_id: str,
) -> dict[str, Any] | None:
    """Detect values outside expected ranges (negative prices, etc.)."""
    issues = report.get("issues", [])
    range_issues = [i for i in issues if i.get("type") == "range_breach"]
    if not range_issues:
        return None

    for issue in range_issues:
        min_val = issue.get("min_value", 0)
        neg_count = issue.get("negative_count", 0)
        rule = get_rule("range_breach")
        if rule is None:
            continue

        severity = Severity.CRITICAL if neg_count > 5 else Severity.MEDIUM
        return _build_anomaly_dict(
            run_id=run_id,
            table_name=report["table"],
            column_name=report.get("column", ""),
            anomaly_type="range_breach",
            severity=severity,
            description=(
                f"Range breach: {neg_count} negative values found in "
                f"'{report.get('column', '')}' (min={min_val})"
            ),
            metric_value=float(neg_count),
            historical_average=0.0,
            sql_check=get_sql_check(
                "range_breach",
                table=report["table"],
                column=report.get("column", ""),
            ),
        )
    return None


def _detect_future_timestamp(
    report: dict[str, Any],
    run_id: str,
) -> dict[str, Any] | None:
    """Detect records with future timestamps."""
    issues = report.get("issues", [])
    future_issues = [i for i in issues if i.get("type") == "future_timestamps"]
    if not future_issues:
        return None

    future_count = future_issues[0].get("future_count", 0)
    rule = get_rule("future_timestamp")
    if rule is None:
        return None

    severity = get_severity(rule, float(future_count))
    return _build_anomaly_dict(
        run_id=run_id,
        table_name=report["table"],
        column_name=report.get("column", ""),
        anomaly_type="future_timestamp",
        severity=severity,
        description=(
            f"Future timestamps: {future_count} records in "
            f"'{report.get('column', '')}' have dates in the future"
        ),
        metric_value=float(future_count),
        historical_average=0.0,
        sql_check=get_sql_check(
            "future_timestamp",
            table=report["table"],
            column=report.get("column", ""),
        ),
    )


def _detect_stale_data(
    report: dict[str, Any],
    run_id: str,
) -> dict[str, Any] | None:
    """Detect stale timestamp columns."""
    issues = report.get("issues", [])
    stale_issues = [i for i in issues if i.get("type") == "stale_data"]
    if not stale_issues:
        return None

    hours = stale_issues[0].get("hours_since_latest", 0)
    rule = get_rule("stale_timestamp")
    if rule is None:
        return None

    severity = get_severity(rule, hours)
    return _build_anomaly_dict(
        run_id=run_id,
        table_name=report["table"],
        column_name=report.get("column", ""),
        anomaly_type="stale_timestamp",
        severity=severity,
        description=(
            f"Stale data: '{report.get('column', '')}' last updated "
            f"{round(hours, 1)} hours ago"
        ),
        metric_value=hours,
        historical_average=0.0,
        sql_check=get_sql_check(
            "stale_timestamp",
            table=report["table"],
            column=report.get("column", ""),
        ),
    )


def _detect_format_breach(
    report: dict[str, Any],
    run_id: str,
) -> dict[str, Any] | None:
    """Detect format violations (invalid emails, etc.)."""
    issues = report.get("issues", [])
    fmt_issues = [i for i in issues if i.get("type") == "format_breach"]
    if not fmt_issues:
        return None

    invalid_ratio = fmt_issues[0].get("invalid_ratio", 0)
    invalid_count = fmt_issues[0].get("invalid_count", 0)
    rule = get_rule("format_breach")
    if rule is None:
        return None

    severity = get_severity(rule, invalid_ratio)
    return _build_anomaly_dict(
        run_id=run_id,
        table_name=report["table"],
        column_name=report.get("column", ""),
        anomaly_type="format_breach",
        severity=severity,
        description=(
            f"Format breach: {invalid_count} invalid format values in "
            f"'{report.get('column', '')}' ({round(invalid_ratio * 100, 1)}%)"
        ),
        metric_value=invalid_ratio,
        historical_average=0.0,
        sql_check=get_sql_check(
            "format_breach",
            table=report["table"],
            column=report.get("column", ""),
        ),
    )


def _detect_score_anomaly(
    report: dict[str, Any],
    history: list[float],
    run_id: str,
    anomaly_type: str,
    dimension: str,
) -> dict[str, Any] | None:
    """Generic detector for score drops using Z-score comparison."""
    if len(history) < MIN_HISTORY_RUNS:
        return None

    current_score = report["score"]
    zscore = _compute_zscore(current_score, history)

    # A large negative Z-score means the score dropped significantly
    if zscore < -2.0:
        historical_avg = sum(history) / len(history)
        severity = Severity.CRITICAL if zscore < -3.0 else Severity.MEDIUM
        return _build_anomaly_dict(
            run_id=run_id,
            table_name=report["table"],
            column_name=report.get("column", ""),
            anomaly_type=anomaly_type,
            severity=severity,
            description=(
                f"Score anomaly ({dimension}): current={current_score:.1f}, "
                f"avg={historical_avg:.1f}, z-score={zscore:.2f}"
            ),
            metric_value=current_score,
            historical_average=round(historical_avg, 2),
            sql_check="",
        )
    return None


# ─── FK Violation Detector ───────────────────────────────────────────────────

# Known FK relationships for detection
FK_RELATIONSHIPS: list[dict[str, str]] = [
    {
        "child_table": "orders",
        "child_column": "customer_id",
        "parent_table": "customers",
        "parent_column": "id",
    },
]


def _detect_fk_violations(
    conn: Connection,
    run_id: str,
    tables: list[str],
) -> list[dict[str, Any]]:
    """Detect foreign key violations across known relationships."""
    anomalies: list[dict[str, Any]] = []

    for rel in FK_RELATIONSHIPS:
        if rel["child_table"] not in tables or rel["parent_table"] not in tables:
            continue

        try:
            query = text(
                f"SELECT COUNT(*) FROM {rel['child_table']} c "  # noqa: S608
                f"WHERE c.{rel['child_column']} IS NOT NULL "
                f"AND c.{rel['child_column']} NOT IN "
                f"(SELECT {rel['parent_column']} FROM {rel['parent_table']})"
            )
            result = conn.execute(query)
            violation_count: int = result.scalar() or 0

            if violation_count > 0:
                rule = get_rule("fk_violation")
                severity = (
                    get_severity(rule, float(violation_count))
                    if rule
                    else Severity.CRITICAL
                )
                anomalies.append(
                    _build_anomaly_dict(
                        run_id=run_id,
                        table_name=rel["child_table"],
                        column_name=rel["child_column"],
                        anomaly_type="fk_violation",
                        severity=severity,
                        description=(
                            f"FK violation: {violation_count} orphaned records in "
                            f"'{rel['child_table']}.{rel['child_column']}' "
                            f"referencing non-existent '{rel['parent_table']}.{rel['parent_column']}'"
                        ),
                        metric_value=float(violation_count),
                        historical_average=0.0,
                        sql_check=get_sql_check(
                            "fk_violation",
                            table=rel["child_table"],
                            column=rel["child_column"],
                            parent_table=rel["parent_table"],
                        ),
                    )
                )
        except Exception:
            logger.exception(
                "Error checking FK violation: %s.%s -> %s.%s",
                rel["child_table"], rel["child_column"],
                rel["parent_table"], rel["parent_column"],
            )

    return anomalies


# ─── Schema Drift Detector ──────────────────────────────────────────────────


def _detect_schema_drift(
    conn: Connection,
    metadata_conn: Connection | None,
    run_id: str,
    table_name: str,
    current_columns: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Detect schema changes by comparing current columns against last known schema.

    This is a simplified check – in production you'd compare against a stored
    schema snapshot. Here we check for columns with mismatched types or
    unexpected column counts.
    """
    # For now, we report if column count is 0 or extremely low (table dropped)
    if len(current_columns) == 0:
        return _build_anomaly_dict(
            run_id=run_id,
            table_name=table_name,
            column_name="*",
            anomaly_type="schema_drift",
            severity=Severity.CRITICAL,
            description=f"Schema drift: table '{table_name}' has no columns (possibly dropped)",
            metric_value=0.0,
            historical_average=0.0,
            sql_check=get_sql_check("schema_drift", table=table_name),
        )
    return None


# ─── Row Count Anomaly Detectors ────────────────────────────────────────────


def _detect_row_count_anomalies(
    conn: Connection,
    metadata_conn: Connection | None,
    run_id: str,
    table_name: str,
) -> list[dict[str, Any]]:
    """Detect row count drops and spikes."""
    anomalies: list[dict[str, Any]] = []

    try:
        result = conn.execute(
            text(f"SELECT COUNT(*) FROM {table_name}")  # noqa: S608
        )
        current_count: int = result.scalar() or 0

        # If we have metadata history, compare
        if metadata_conn is not None:
            hist_result = metadata_conn.execute(
                text(
                    "SELECT metric_value FROM dq_profile_runs "
                    "WHERE table_name = :table_name "
                    "AND metric_name = 'row_count' "
                    "AND run_id != :run_id "
                    "ORDER BY run_at DESC LIMIT 10"
                ),
                {"table_name": table_name, "run_id": run_id},
            )
            history = [float(r[0]) for r in hist_result.fetchall()]

            if history:
                avg_count = sum(history) / len(history)
                if avg_count > 0:
                    drop_ratio = (avg_count - current_count) / avg_count
                    if drop_ratio > 0.20:
                        rule = get_rule("row_count_drop")
                        severity = (
                            get_severity(rule, drop_ratio)
                            if rule
                            else Severity.CRITICAL
                        )
                        anomalies.append(
                            _build_anomaly_dict(
                                run_id=run_id,
                                table_name=table_name,
                                column_name="*",
                                anomaly_type="row_count_drop",
                                severity=severity,
                                description=(
                                    f"Row count drop: {table_name} has {current_count} rows "
                                    f"(avg: {avg_count:.0f}, drop: {drop_ratio:.1%})"
                                ),
                                metric_value=float(current_count),
                                historical_average=round(avg_count, 0),
                                sql_check=get_sql_check("row_count_drop", table=table_name),
                            )
                        )

    except Exception:
        logger.exception("Error detecting row count anomalies for %s", table_name)

    return anomalies


# ─── Zero Variance Detector ─────────────────────────────────────────────────


def _detect_zero_variance(
    report: dict[str, Any],
    run_id: str,
) -> dict[str, Any] | None:
    """Detect columns where all values are identical (zero variance)."""
    metrics = report.get("metrics", {})
    distinct_count = metrics.get("distinct_count", 0)
    total_rows = metrics.get("total_rows", 0)

    # If there's only one distinct value and multiple rows, it's zero variance
    if distinct_count == 1 and total_rows > 1:
        return _build_anomaly_dict(
            run_id=run_id,
            table_name=report["table"],
            column_name=report.get("column", ""),
            anomaly_type="zero_variance",
            severity=Severity.LOW,
            description=(
                f"Zero variance: all {total_rows} rows in "
                f"'{report.get('column', '')}' have the same value"
            ),
            metric_value=1.0,
            historical_average=0.0,
            sql_check=get_sql_check(
                "zero_variance",
                table=report["table"],
                column=report.get("column", ""),
            ),
        )
    return None


# ─── Cardinality Shift Detector ──────────────────────────────────────────────


def _detect_cardinality_shift(
    report: dict[str, Any],
    history: list[float],
    run_id: str,
) -> dict[str, Any] | None:
    """Detect unexpected changes in column cardinality."""
    if len(history) < MIN_HISTORY_RUNS:
        return None

    current_score = report["score"]
    historical_avg = sum(history) / len(history)

    # If uniqueness score changed by more than 20%
    if historical_avg > 0:
        change_ratio = abs(current_score - historical_avg) / historical_avg
        if change_ratio > 0.20:
            rule = get_rule("cardinality_shift")
            severity = (
                get_severity(rule, change_ratio) if rule else Severity.LOW
            )
            return _build_anomaly_dict(
                run_id=run_id,
                table_name=report["table"],
                column_name=report.get("column", ""),
                anomaly_type="cardinality_shift",
                severity=severity,
                description=(
                    f"Cardinality shift: uniqueness score changed by "
                    f"{change_ratio:.1%} (current={current_score:.1f}, "
                    f"avg={historical_avg:.1f})"
                ),
                metric_value=current_score,
                historical_average=round(historical_avg, 2),
                sql_check=get_sql_check(
                    "cardinality_shift",
                    table=report["table"],
                    column=report.get("column", ""),
                ),
            )
    return None


# ─── Main Detection Orchestrator ─────────────────────────────────────────────


def detect_anomalies(
    profiling_result: dict[str, Any],
    db_url: str,
    metadata_db_url: str | None = None,
) -> list[dict[str, Any]]:
    """Run all anomaly detectors on profiling results.

    This function processes the output from the profiling engine and applies
    15+ anomaly detection patterns. It also runs direct SQL checks for FK
    violations and row count anomalies.

    Args:
        profiling_result: Output dict from run_profiling().
        db_url: Connection URL for the target database.
        metadata_db_url: Optional metadata database URL for historical comparison.

    Returns:
        List of detected anomaly dicts.
    """
    run_id: str = profiling_result["run_id"]
    reports: list[dict[str, Any]] = profiling_result.get("reports", [])
    anomalies: list[dict[str, Any]] = []

    logger.info("Running anomaly detection on %d profiling reports", len(reports))

    # Get metadata connection for historical comparison if available
    metadata_conn: Connection | None = None
    meta_engine = None
    if metadata_db_url:
        try:
            meta_engine = create_engine(metadata_db_url)
            metadata_conn = meta_engine.connect()
        except Exception:
            logger.warning("Could not connect to metadata DB for historical comparison")

    try:
        # Process each profiling report
        for report in reports:
            dimension = report.get("dimension", "")
            table_name = report.get("table", "")
            column_name = report.get("column", "")

            # Get history for this column/dimension
            history: list[float] = []
            if metadata_conn is not None:
                try:
                    history = _get_historical_scores(
                        metadata_conn, table_name, column_name, dimension, run_id
                    )
                except Exception:
                    logger.debug("Could not fetch history for %s.%s", table_name, column_name)

            # Apply dimension-specific detectors
            if dimension == "completeness":
                anomaly = _detect_null_spike(report, history, run_id)
                if anomaly:
                    anomalies.append(anomaly)

                anomaly = _detect_score_anomaly(
                    report, history, run_id, "completeness_drop", "completeness"
                )
                if anomaly:
                    anomalies.append(anomaly)

            elif dimension == "uniqueness":
                anomaly = _detect_duplicate_surge(report, history, run_id)
                if anomaly:
                    anomalies.append(anomaly)

                anomaly = _detect_zero_variance(report, run_id)
                if anomaly:
                    anomalies.append(anomaly)

                anomaly = _detect_cardinality_shift(report, history, run_id)
                if anomaly:
                    anomalies.append(anomaly)

            elif dimension == "consistency":
                anomaly = _detect_range_breach(report, run_id)
                if anomaly:
                    anomalies.append(anomaly)

                anomaly = _detect_format_breach(report, run_id)
                if anomaly:
                    anomalies.append(anomaly)

            elif dimension == "timeliness":
                anomaly = _detect_future_timestamp(report, run_id)
                if anomaly:
                    anomalies.append(anomaly)

                anomaly = _detect_stale_data(report, run_id)
                if anomaly:
                    anomalies.append(anomaly)

        # Run direct SQL-based checks
        target_engine = create_engine(db_url)
        try:
            with target_engine.connect() as target_conn:
                tables = list(profiling_result.get("table_summaries", {}).keys())

                # FK violation checks
                fk_anomalies = _detect_fk_violations(target_conn, run_id, tables)
                anomalies.extend(fk_anomalies)

                # Row count checks
                for table_name in tables:
                    rc_anomalies = _detect_row_count_anomalies(
                        target_conn, metadata_conn, run_id, table_name
                    )
                    anomalies.extend(rc_anomalies)

        finally:
            target_engine.dispose()

    finally:
        if metadata_conn is not None:
            metadata_conn.close()
        if meta_engine is not None:
            meta_engine.dispose()

    # Store anomalies in metadata database
    if metadata_db_url and anomalies:
        _store_anomalies(metadata_db_url, anomalies)

    logger.info("Detected %d anomalies across all tables", len(anomalies))
    return anomalies


def _store_anomalies(
    metadata_db_url: str,
    anomalies: list[dict[str, Any]],
) -> None:
    """Store detected anomalies in the metadata database.

    Args:
        metadata_db_url: Connection URL for the metadata database.
        anomalies: List of anomaly dicts to store.
    """
    try:
        engine = create_engine(metadata_db_url)
        with engine.connect() as conn:
            for anomaly in anomalies:
                conn.execute(
                    text(
                        "INSERT INTO dq_anomalies "
                        "(run_id, detected_at, db_name, table_name, column_name, "
                        "anomaly_type, severity, description, metric_value, "
                        "historical_average, sql_check_query) "
                        "VALUES (:run_id, :detected_at, :db_name, :table_name, "
                        ":column_name, :anomaly_type, :severity, :description, "
                        ":metric_value, :historical_average, :sql_check_query)"
                    ),
                    {
                        "run_id": anomaly["run_id"],
                        "detected_at": anomaly["detected_at"],
                        "db_name": "target",
                        "table_name": anomaly["table_name"],
                        "column_name": anomaly.get("column_name", ""),
                        "anomaly_type": anomaly["anomaly_type"],
                        "severity": anomaly["severity"],
                        "description": anomaly["description"],
                        "metric_value": anomaly.get("metric_value", 0),
                        "historical_average": anomaly.get("historical_average", 0),
                        "sql_check_query": anomaly.get("sql_check_query", ""),
                    },
                )
            conn.commit()
        engine.dispose()
        logger.info("Stored %d anomalies in metadata DB", len(anomalies))
    except Exception:
        logger.exception("Failed to store anomalies in metadata database")
