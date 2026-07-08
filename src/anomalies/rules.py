"""Anomaly severity rules and threshold configuration."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    """Anomaly severity levels."""
    LOW = "low"
    MEDIUM = "medium"
    CRITICAL = "critical"


@dataclass
class AnomalyRule:
    """Defines thresholds and severity for an anomaly type.

    Attributes:
        anomaly_type: Identifier for the anomaly pattern.
        description: Human-readable description.
        default_severity: Default severity if thresholds not breached.
        medium_threshold: Metric value above which severity becomes MEDIUM.
        critical_threshold: Metric value above which severity becomes CRITICAL.
        sql_check_template: SQL template to verify the anomaly (use {table}, {column} placeholders).
    """
    anomaly_type: str
    description: str
    default_severity: Severity = Severity.LOW
    medium_threshold: float = 0.1
    critical_threshold: float = 0.3
    sql_check_template: str = ""


# ─── Pre-defined anomaly rules for all 15+ patterns ─────────────────────────

ANOMALY_RULES: dict[str, AnomalyRule] = {
    "null_spike": AnomalyRule(
        anomaly_type="null_spike",
        description="Significant increase in NULL values compared to historical baseline",
        default_severity=Severity.MEDIUM,
        medium_threshold=0.10,
        critical_threshold=0.30,
        sql_check_template=(
            "SELECT COUNT(*) AS null_count FROM {table} WHERE {column} IS NULL"
        ),
    ),
    "duplicate_surge": AnomalyRule(
        anomaly_type="duplicate_surge",
        description="Sudden increase in duplicate values",
        default_severity=Severity.MEDIUM,
        medium_threshold=0.05,
        critical_threshold=0.15,
        sql_check_template=(
            "SELECT {column}, COUNT(*) AS freq FROM {table} "
            "GROUP BY {column} HAVING COUNT(*) > 1 ORDER BY freq DESC"
        ),
    ),
    "fk_violation": AnomalyRule(
        anomaly_type="fk_violation",
        description="Foreign key references point to non-existent parent records",
        default_severity=Severity.CRITICAL,
        medium_threshold=1,
        critical_threshold=5,
        sql_check_template=(
            "SELECT {column} FROM {table} WHERE {column} NOT IN "
            "(SELECT id FROM {parent_table}) AND {column} IS NOT NULL"
        ),
    ),
    "range_breach": AnomalyRule(
        anomaly_type="range_breach",
        description="Values fall outside expected min/max boundaries",
        default_severity=Severity.MEDIUM,
        medium_threshold=0.01,
        critical_threshold=0.05,
        sql_check_template=(
            "SELECT COUNT(*) FROM {table} WHERE {column} < 0"
        ),
    ),
    "schema_drift": AnomalyRule(
        anomaly_type="schema_drift",
        description="Table schema has changed (columns added/removed/type changed)",
        default_severity=Severity.CRITICAL,
        medium_threshold=1,
        critical_threshold=3,
        sql_check_template="SELECT column_name, data_type FROM information_schema.columns WHERE table_name = '{table}'",
    ),
    "row_count_drop": AnomalyRule(
        anomaly_type="row_count_drop",
        description="Significant drop in row count compared to historical trend",
        default_severity=Severity.CRITICAL,
        medium_threshold=0.10,
        critical_threshold=0.20,
        sql_check_template="SELECT COUNT(*) FROM {table}",
    ),
    "row_count_spike": AnomalyRule(
        anomaly_type="row_count_spike",
        description="Unexpected surge in row count",
        default_severity=Severity.MEDIUM,
        medium_threshold=0.50,
        critical_threshold=1.0,
        sql_check_template="SELECT COUNT(*) FROM {table}",
    ),
    "stale_timestamp": AnomalyRule(
        anomaly_type="stale_timestamp",
        description="Latest timestamp has not been updated within threshold",
        default_severity=Severity.MEDIUM,
        medium_threshold=24,
        critical_threshold=72,
        sql_check_template="SELECT MAX({column}) FROM {table}",
    ),
    "future_timestamp": AnomalyRule(
        anomaly_type="future_timestamp",
        description="Records contain timestamps set in the future",
        default_severity=Severity.MEDIUM,
        medium_threshold=1,
        critical_threshold=5,
        sql_check_template="SELECT COUNT(*) FROM {table} WHERE {column} > NOW()",
    ),
    "type_mismatch": AnomalyRule(
        anomaly_type="type_mismatch",
        description="Values do not conform to the expected data type",
        default_severity=Severity.MEDIUM,
        medium_threshold=0.01,
        critical_threshold=0.05,
        sql_check_template=(
            "SELECT COUNT(*) FROM {table} WHERE {column} IS NOT NULL "
            "AND pg_typeof({column})::text != '{expected_type}'"
        ),
    ),
    "numeric_outlier": AnomalyRule(
        anomaly_type="numeric_outlier",
        description="Numeric values with Z-score exceeding threshold",
        default_severity=Severity.LOW,
        medium_threshold=3.0,
        critical_threshold=5.0,
        sql_check_template=(
            "SELECT {column}, "
            "({column} - AVG({column}) OVER()) / NULLIF(STDDEV({column}) OVER(), 0) AS zscore "
            "FROM {table} WHERE {column} IS NOT NULL"
        ),
    ),
    "zero_variance": AnomalyRule(
        anomaly_type="zero_variance",
        description="Column has zero variance (all values identical)",
        default_severity=Severity.LOW,
        medium_threshold=1,
        critical_threshold=1,
        sql_check_template=(
            "SELECT COUNT(DISTINCT {column}) AS distinct_count FROM {table}"
        ),
    ),
    "format_breach": AnomalyRule(
        anomaly_type="format_breach",
        description="Values do not match expected format patterns (e.g., email, phone)",
        default_severity=Severity.MEDIUM,
        medium_threshold=0.05,
        critical_threshold=0.15,
        sql_check_template=(
            "SELECT {column} FROM {table} WHERE {column} IS NOT NULL "
            "AND {column} !~ '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{{2,}}$'"
        ),
    ),
    "cardinality_shift": AnomalyRule(
        anomaly_type="cardinality_shift",
        description="Unexpected change in number of distinct categories",
        default_severity=Severity.LOW,
        medium_threshold=0.20,
        critical_threshold=0.50,
        sql_check_template=(
            "SELECT {column}, COUNT(*) FROM {table} GROUP BY {column} ORDER BY COUNT(*) DESC"
        ),
    ),
    "data_volume_drift": AnomalyRule(
        anomaly_type="data_volume_drift",
        description="Significant deviation in total data volume between runs",
        default_severity=Severity.MEDIUM,
        medium_threshold=0.25,
        critical_threshold=0.50,
        sql_check_template="SELECT COUNT(*) FROM {table}",
    ),
}


def get_severity(rule: AnomalyRule, metric_value: float) -> Severity:
    """Determine severity based on the metric value and rule thresholds.

    Args:
        rule: The anomaly rule with threshold definitions.
        metric_value: The observed metric value to evaluate.

    Returns:
        Severity level (LOW, MEDIUM, or CRITICAL).
    """
    abs_val = abs(metric_value)
    if abs_val >= rule.critical_threshold:
        return Severity.CRITICAL
    elif abs_val >= rule.medium_threshold:
        return Severity.MEDIUM
    return Severity.LOW


def get_rule(anomaly_type: str) -> AnomalyRule | None:
    """Look up an anomaly rule by type name.

    Args:
        anomaly_type: The anomaly type identifier.

    Returns:
        The matching AnomalyRule or None.
    """
    return ANOMALY_RULES.get(anomaly_type)


def get_sql_check(anomaly_type: str, **kwargs: str) -> str:
    """Generate a SQL check query for an anomaly type.

    Args:
        anomaly_type: The anomaly type identifier.
        **kwargs: Template variables (table, column, parent_table, etc.).

    Returns:
        Formatted SQL query string.
    """
    rule = ANOMALY_RULES.get(anomaly_type)
    if rule is None:
        return ""
    try:
        return rule.sql_check_template.format(**kwargs)
    except KeyError:
        return rule.sql_check_template
