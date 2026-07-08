"""Completeness profiler: measures NULL ratios and missing value patterns."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

logger = logging.getLogger(__name__)


def profile_completeness(
    conn: Connection,
    table_name: str,
    columns: list[dict[str, Any]],
    db_type: str = "postgresql",
) -> list[dict[str, Any]]:
    """Profile completeness for all columns of a table.

    Calculates null counts, null ratios, and a completeness score
    (100 - null_ratio * 100) for each column.

    Args:
        conn: Active SQLAlchemy connection.
        table_name: Name of the table to profile.
        columns: List of column metadata dicts with at least a 'name' key.
        db_type: Database dialect ('postgresql' or 'mysql').

    Returns:
        List of quality report dicts, one per column.
    """
    reports: list[dict[str, Any]] = []

    # Get total row count
    row_count_result = conn.execute(
        text(f"SELECT COUNT(*) AS cnt FROM {table_name}")  # noqa: S608
    )
    total_rows: int = row_count_result.scalar() or 0

    if total_rows == 0:
        logger.warning("Table %s has zero rows, skipping completeness profiling", table_name)
        return reports

    for col in columns:
        col_name: str = col["name"]
        try:
            null_result = conn.execute(
                text(
                    f"SELECT COUNT(*) AS null_count "  # noqa: S608
                    f"FROM {table_name} "
                    f"WHERE {col_name} IS NULL"
                )
            )
            null_count: int = null_result.scalar() or 0
            null_ratio: float = null_count / total_rows if total_rows > 0 else 0.0
            score: float = round((1.0 - null_ratio) * 100, 2)

            issues: list[dict[str, Any]] = []
            if null_ratio > 0.0:
                issues.append({
                    "type": "null_values",
                    "null_count": null_count,
                    "null_ratio": round(null_ratio, 4),
                    "message": (
                        f"Column '{col_name}' has {null_count}/{total_rows} "
                        f"NULL values ({round(null_ratio * 100, 1)}%)"
                    ),
                })

            reports.append({
                "dimension": "completeness",
                "table": table_name,
                "column": col_name,
                "score": score,
                "metrics": {
                    "total_rows": total_rows,
                    "null_count": null_count,
                    "null_ratio": round(null_ratio, 4),
                },
                "issues": issues,
            })

            logger.debug(
                "Completeness: %s.%s — score=%.2f, nulls=%d/%d",
                table_name, col_name, score, null_count, total_rows,
            )

        except Exception:
            logger.exception("Error profiling completeness for %s.%s", table_name, col_name)

    return reports
