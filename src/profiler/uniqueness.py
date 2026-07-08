"""Uniqueness profiler: measures duplicate values and cardinality."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

logger = logging.getLogger(__name__)


def profile_uniqueness(
    conn: Connection,
    table_name: str,
    columns: list[dict[str, Any]],
    db_type: str = "postgresql",
) -> list[dict[str, Any]]:
    """Profile uniqueness for all columns of a table.

    Calculates distinct counts, duplicate counts, and a uniqueness score
    (distinct_count / total_rows * 100) for each column.

    Args:
        conn: Active SQLAlchemy connection.
        table_name: Name of the table to profile.
        columns: List of column metadata dicts with at least a 'name' key.
        db_type: Database dialect ('postgresql' or 'mysql').

    Returns:
        List of quality report dicts, one per column.
    """
    reports: list[dict[str, Any]] = []

    row_count_result = conn.execute(
        text(f"SELECT COUNT(*) AS cnt FROM {table_name}")  # noqa: S608
    )
    total_rows: int = row_count_result.scalar() or 0

    if total_rows == 0:
        logger.warning("Table %s has zero rows, skipping uniqueness profiling", table_name)
        return reports

    for col in columns:
        col_name: str = col["name"]
        try:
            # Count distinct non-null values
            distinct_result = conn.execute(
                text(
                    f"SELECT COUNT(DISTINCT {col_name}) AS distinct_count "  # noqa: S608
                    f"FROM {table_name}"
                )
            )
            distinct_count: int = distinct_result.scalar() or 0

            # Count rows with non-null values for this column
            non_null_result = conn.execute(
                text(
                    f"SELECT COUNT({col_name}) AS non_null_count "  # noqa: S608
                    f"FROM {table_name}"
                )
            )
            non_null_count: int = non_null_result.scalar() or 0

            duplicate_count: int = non_null_count - distinct_count
            uniqueness_ratio: float = (
                distinct_count / non_null_count if non_null_count > 0 else 1.0
            )
            score: float = round(uniqueness_ratio * 100, 2)

            issues: list[dict[str, Any]] = []
            if duplicate_count > 0:
                # Find the most common duplicate values
                if db_type == "mysql":
                    top_dupes_query = (
                        f"SELECT {col_name}, COUNT(*) AS freq "  # noqa: S608
                        f"FROM {table_name} "
                        f"WHERE {col_name} IS NOT NULL "
                        f"GROUP BY {col_name} "
                        f"HAVING COUNT(*) > 1 "
                        f"ORDER BY freq DESC LIMIT 5"
                    )
                else:
                    top_dupes_query = (
                        f"SELECT {col_name}, COUNT(*) AS freq "  # noqa: S608
                        f"FROM {table_name} "
                        f"WHERE {col_name} IS NOT NULL "
                        f"GROUP BY {col_name} "
                        f"HAVING COUNT(*) > 1 "
                        f"ORDER BY freq DESC LIMIT 5"
                    )

                dupe_rows = conn.execute(text(top_dupes_query)).fetchall()
                top_duplicates = [
                    {"value": str(row[0]), "count": row[1]} for row in dupe_rows
                ]

                issues.append({
                    "type": "duplicates",
                    "duplicate_count": duplicate_count,
                    "duplicate_ratio": round(1 - uniqueness_ratio, 4),
                    "top_duplicates": top_duplicates,
                    "message": (
                        f"Column '{col_name}' has {duplicate_count} duplicate values "
                        f"across {non_null_count} non-null rows"
                    ),
                })

            reports.append({
                "dimension": "uniqueness",
                "table": table_name,
                "column": col_name,
                "score": score,
                "metrics": {
                    "total_rows": total_rows,
                    "non_null_count": non_null_count,
                    "distinct_count": distinct_count,
                    "duplicate_count": duplicate_count,
                    "uniqueness_ratio": round(uniqueness_ratio, 4),
                },
                "issues": issues,
            })

            logger.debug(
                "Uniqueness: %s.%s — score=%.2f, distinct=%d, dupes=%d",
                table_name, col_name, score, distinct_count, duplicate_count,
            )

        except Exception:
            logger.exception("Error profiling uniqueness for %s.%s", table_name, col_name)

    return reports
