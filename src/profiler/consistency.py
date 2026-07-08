"""Consistency profiler: validates data formats, ranges, and type conformity."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

logger = logging.getLogger(__name__)

# Columns known to hold numeric data that should be non-negative
POSITIVE_NUMERIC_COLUMNS: set[str] = {
    "price", "unit_price", "total_amount", "quantity", "inventory_count",
    "amount", "cost", "revenue", "salary", "balance",
}

# Simple email regex pattern (compatible with both PG and MySQL)
EMAIL_PATTERN_PG = r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$'
EMAIL_PATTERN_MYSQL = '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\\\.[A-Za-z]{2,}$'


def _is_numeric_type(col_type: str) -> bool:
    """Check if a column type string represents a numeric type."""
    numeric_keywords = {
        "int", "integer", "bigint", "smallint", "tinyint",
        "numeric", "decimal", "float", "double", "real",
        "serial", "money",
    }
    col_type_lower = col_type.lower()
    return any(kw in col_type_lower for kw in numeric_keywords)


def _is_text_type(col_type: str) -> bool:
    """Check if a column type string represents a text type."""
    text_keywords = {"varchar", "char", "text", "string", "clob"}
    col_type_lower = col_type.lower()
    return any(kw in col_type_lower for kw in text_keywords)


def _profile_numeric_consistency(
    conn: Connection,
    table_name: str,
    col_name: str,
    total_rows: int,
    db_type: str,
) -> dict[str, Any]:
    """Profile consistency for a numeric column (range checks)."""
    stats_result = conn.execute(
        text(
            f"SELECT MIN({col_name}) AS min_val, "  # noqa: S608
            f"MAX({col_name}) AS max_val, "
            f"AVG({col_name}) AS avg_val "
            f"FROM {table_name} WHERE {col_name} IS NOT NULL"
        )
    )
    row = stats_result.fetchone()
    min_val = float(row[0]) if row and row[0] is not None else None
    max_val = float(row[1]) if row and row[1] is not None else None
    avg_val = float(row[2]) if row and row[2] is not None else None

    issues: list[dict[str, Any]] = []
    score: float = 100.0

    # Check for negative values in columns that should be positive
    col_lower = col_name.lower()
    if col_lower in POSITIVE_NUMERIC_COLUMNS and min_val is not None and min_val < 0:
        neg_result = conn.execute(
            text(
                f"SELECT COUNT(*) FROM {table_name} "  # noqa: S608
                f"WHERE {col_name} < 0"
            )
        )
        neg_count: int = neg_result.scalar() or 0
        neg_ratio = neg_count / total_rows if total_rows > 0 else 0.0
        score = round((1.0 - neg_ratio) * 100, 2)

        issues.append({
            "type": "range_breach",
            "subtype": "negative_values",
            "negative_count": neg_count,
            "min_value": min_val,
            "message": (
                f"Column '{col_name}' has {neg_count} negative values "
                f"(min={min_val}), expected non-negative"
            ),
        })

    return {
        "metrics": {
            "min_value": min_val,
            "max_value": max_val,
            "avg_value": round(avg_val, 4) if avg_val is not None else None,
        },
        "issues": issues,
        "score": score,
    }


def _profile_email_consistency(
    conn: Connection,
    table_name: str,
    col_name: str,
    total_rows: int,
    db_type: str,
) -> dict[str, Any]:
    """Profile format consistency for email-like columns."""
    issues: list[dict[str, Any]] = []

    # Count non-null values
    non_null_result = conn.execute(
        text(
            f"SELECT COUNT(*) FROM {table_name} "  # noqa: S608
            f"WHERE {col_name} IS NOT NULL"
        )
    )
    non_null_count: int = non_null_result.scalar() or 0

    if non_null_count == 0:
        return {"metrics": {}, "issues": [], "score": 100.0}

    # Count invalid emails using regex
    if db_type == "postgresql":
        invalid_query = (
            f"SELECT COUNT(*) FROM {table_name} "  # noqa: S608
            f"WHERE {col_name} IS NOT NULL "
            f"AND {col_name} !~ '{EMAIL_PATTERN_PG}'"
        )
    elif "sqlite" in db_type:
        invalid_query = (
            f"SELECT COUNT(*) FROM {table_name} "  # noqa: S608
            f"WHERE {col_name} IS NOT NULL "
            f"AND {col_name} NOT LIKE '%@%.%'"
        )
    else:
        invalid_query = (
            f"SELECT COUNT(*) FROM {table_name} "  # noqa: S608
            f"WHERE {col_name} IS NOT NULL "
            f"AND {col_name} NOT REGEXP '{EMAIL_PATTERN_MYSQL}'"
        )

    try:
        invalid_result = conn.execute(text(invalid_query))
        invalid_count: int = invalid_result.scalar() or 0
    except Exception:
        logger.warning("Regex not supported for email check on %s.%s", table_name, col_name)
        invalid_count = 0

    invalid_ratio = invalid_count / non_null_count if non_null_count > 0 else 0.0
    score = round((1.0 - invalid_ratio) * 100, 2)

    if invalid_count > 0:
        issues.append({
            "type": "format_breach",
            "subtype": "invalid_email",
            "invalid_count": invalid_count,
            "invalid_ratio": round(invalid_ratio, 4),
            "message": (
                f"Column '{col_name}' has {invalid_count}/{non_null_count} "
                f"invalid email formats ({round(invalid_ratio * 100, 1)}%)"
            ),
        })

    return {
        "metrics": {
            "non_null_count": non_null_count,
            "invalid_format_count": invalid_count,
            "invalid_format_ratio": round(invalid_ratio, 4),
        },
        "issues": issues,
        "score": score,
    }


def profile_consistency(
    conn: Connection,
    table_name: str,
    columns: list[dict[str, Any]],
    db_type: str = "postgresql",
) -> list[dict[str, Any]]:
    """Profile consistency for all columns of a table.

    Checks numeric ranges (negative values in price columns) and
    text format consistency (email validation).

    Args:
        conn: Active SQLAlchemy connection.
        table_name: Name of the table to profile.
        columns: List of column metadata dicts with 'name' and 'type' keys.
        db_type: Database dialect ('postgresql' or 'mysql').

    Returns:
        List of quality report dicts, one per column checked.
    """
    reports: list[dict[str, Any]] = []

    row_count_result = conn.execute(
        text(f"SELECT COUNT(*) FROM {table_name}")  # noqa: S608
    )
    total_rows: int = row_count_result.scalar() or 0

    if total_rows == 0:
        logger.warning("Table %s has zero rows, skipping consistency profiling", table_name)
        return reports

    for col in columns:
        col_name: str = col["name"]
        col_type: str = col.get("type", "unknown")

        try:
            if _is_numeric_type(col_type):
                result = _profile_numeric_consistency(
                    conn, table_name, col_name, total_rows, db_type
                )
                reports.append({
                    "dimension": "consistency",
                    "table": table_name,
                    "column": col_name,
                    "score": result["score"],
                    "metrics": result["metrics"],
                    "issues": result["issues"],
                })

            elif _is_text_type(col_type) and "email" in col_name.lower():
                result = _profile_email_consistency(
                    conn, table_name, col_name, total_rows, db_type
                )
                reports.append({
                    "dimension": "consistency",
                    "table": table_name,
                    "column": col_name,
                    "score": result["score"],
                    "metrics": result["metrics"],
                    "issues": result["issues"],
                })

            logger.debug("Consistency: %s.%s profiled", table_name, col_name)

        except Exception:
            logger.exception("Error profiling consistency for %s.%s", table_name, col_name)

    return reports
