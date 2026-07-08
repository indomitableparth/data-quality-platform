"""Timeliness profiler: measures data freshness, stale records, and future timestamps."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

logger = logging.getLogger(__name__)

# Default hours after which data is considered stale
DEFAULT_STALE_THRESHOLD_HOURS: int = 24


def _is_timestamp_type(col_type: str) -> bool:
    """Check if a column type string represents a timestamp/date type."""
    ts_keywords = {"timestamp", "datetime", "date", "time"}
    col_type_lower = col_type.lower()
    return any(kw in col_type_lower for kw in ts_keywords)


def profile_timeliness(
    conn: Connection,
    table_name: str,
    columns: list[dict[str, Any]],
    db_type: str = "postgresql",
    stale_threshold_hours: int = DEFAULT_STALE_THRESHOLD_HOURS,
) -> list[dict[str, Any]]:
    """Profile timeliness for timestamp columns of a table.

    Checks for:
    - Data freshness: how recently the latest record was updated.
    - Future timestamps: records with dates in the future.
    - Stale data: no updates within the configured threshold.

    Args:
        conn: Active SQLAlchemy connection.
        table_name: Name of the table to profile.
        columns: List of column metadata dicts with 'name' and 'type' keys.
        db_type: Database dialect ('postgresql' or 'mysql').
        stale_threshold_hours: Hours after which data is considered stale.

    Returns:
        List of quality report dicts, one per timestamp column.
    """
    reports: list[dict[str, Any]] = []
    now = datetime.now(tz=timezone.utc)

    row_count_result = conn.execute(
        text(f"SELECT COUNT(*) FROM {table_name}")  # noqa: S608
    )
    total_rows: int = row_count_result.scalar() or 0

    if total_rows == 0:
        logger.warning("Table %s has zero rows, skipping timeliness profiling", table_name)
        return reports

    ts_columns = [c for c in columns if _is_timestamp_type(c.get("type", ""))]

    for col in ts_columns:
        col_name: str = col["name"]
        try:
            # Get min/max timestamps
            stats_result = conn.execute(
                text(
                    f"SELECT MIN({col_name}) AS min_ts, "  # noqa: S608
                    f"MAX({col_name}) AS max_ts "
                    f"FROM {table_name} WHERE {col_name} IS NOT NULL"
                )
            )
            row = stats_result.fetchone()

            if row is None or row[0] is None:
                reports.append({
                    "dimension": "timeliness",
                    "table": table_name,
                    "column": col_name,
                    "score": 0.0,
                    "metrics": {"all_null": True},
                    "issues": [{
                        "type": "all_null_timestamps",
                        "message": f"Column '{col_name}' has no non-null timestamps",
                    }],
                })
                continue

            min_ts: datetime = row[0] if isinstance(row[0], datetime) else datetime.fromisoformat(str(row[0]))
            max_ts: datetime = row[1] if isinstance(row[1], datetime) else datetime.fromisoformat(str(row[1]))

            # Make timezone-aware if naive
            if min_ts.tzinfo is None:
                min_ts = min_ts.replace(tzinfo=timezone.utc)
            if max_ts.tzinfo is None:
                max_ts = max_ts.replace(tzinfo=timezone.utc)

            issues: list[dict[str, Any]] = []
            score: float = 100.0

            # Check for future timestamps
            now_fn = "CURRENT_TIMESTAMP"  # works in PostgreSQL, MySQL, SQLite
            future_query = (
                f"SELECT COUNT(*) FROM {table_name} "  # noqa: S608
                f"WHERE {col_name} > {now_fn}"
            )

            future_result = conn.execute(text(future_query))
            future_count: int = future_result.scalar() or 0

            if future_count > 0:
                future_ratio = future_count / total_rows
                score -= future_ratio * 50  # Penalize up to 50 points
                issues.append({
                    "type": "future_timestamps",
                    "future_count": future_count,
                    "future_ratio": round(future_ratio, 4),
                    "message": (
                        f"Column '{col_name}' has {future_count} records "
                        f"with future timestamps"
                    ),
                })

            # Check staleness
            hours_since_latest = (now - max_ts).total_seconds() / 3600
            is_stale = hours_since_latest > stale_threshold_hours

            if is_stale:
                score -= 30  # Penalize for stale data
                issues.append({
                    "type": "stale_data",
                    "hours_since_latest": round(hours_since_latest, 1),
                    "threshold_hours": stale_threshold_hours,
                    "message": (
                        f"Column '{col_name}' latest value is {round(hours_since_latest, 1)}h old "
                        f"(threshold: {stale_threshold_hours}h)"
                    ),
                })

            score = max(0.0, round(score, 2))

            reports.append({
                "dimension": "timeliness",
                "table": table_name,
                "column": col_name,
                "score": score,
                "metrics": {
                    "min_timestamp": min_ts.isoformat(),
                    "max_timestamp": max_ts.isoformat(),
                    "hours_since_latest": round(hours_since_latest, 1),
                    "future_count": future_count,
                    "is_stale": is_stale,
                },
                "issues": issues,
            })

            logger.debug(
                "Timeliness: %s.%s — score=%.2f, latest=%s, future=%d",
                table_name, col_name, score, max_ts.isoformat(), future_count,
            )

        except Exception:
            logger.exception("Error profiling timeliness for %s.%s", table_name, col_name)

    return reports
