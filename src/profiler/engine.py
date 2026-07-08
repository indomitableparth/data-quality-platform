"""Profiling engine orchestrator: connects to databases and runs all profilers."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Connection, Engine

from src.profiler.completeness import profile_completeness
from src.profiler.consistency import profile_consistency
from src.profiler.timeliness import profile_timeliness
from src.profiler.uniqueness import profile_uniqueness

logger = logging.getLogger(__name__)


def _detect_db_type(db_url: str) -> str:
    """Detect database type from connection URL."""
    if "sqlite" in db_url:
        return "sqlite"
    elif "postgresql" in db_url or "postgres" in db_url:
        return "postgresql"
    elif "mysql" in db_url:
        return "mysql"
    else:
        return "unknown"


def _get_table_columns(engine: Engine, table_name: str) -> list[dict[str, Any]]:
    """Get column metadata for a table using SQLAlchemy inspect."""
    inspector = inspect(engine)
    columns: list[dict[str, Any]] = []
    for col in inspector.get_columns(table_name):
        columns.append({
            "name": col["name"],
            "type": str(col["type"]),
            "nullable": col.get("nullable", True),
        })
    return columns


def _get_user_tables(engine: Engine, db_type: str) -> list[str]:
    """Get list of user tables (excluding metadata tables)."""
    inspector = inspect(engine)
    all_tables: list[str] = inspector.get_table_names()
    # Exclude our own metadata tables
    excluded = {"dq_profile_runs", "dq_anomalies"}
    return [t for t in all_tables if t not in excluded]


def _store_profile_results(
    metadata_conn: Connection,
    run_id: str,
    run_at: datetime,
    db_type: str,
    db_name: str,
    reports: list[dict[str, Any]],
) -> None:
    """Store profiling results in the metadata database."""
    import json

    issues_cast = ":issues"

    for report in reports:
        try:
            metadata_conn.execute(
                text(
                    "INSERT INTO dq_profile_runs "
                    "(run_id, run_at, db_type, db_name, table_name, column_name, "
                    "dimension, metric_name, metric_value, score, issues) "
                    "VALUES (:run_id, :run_at, :db_type, :db_name, :table_name, "
                    ":column_name, :dimension, :metric_name, :metric_value, "
                    f":score, {issues_cast})"
                ),
                {
                    "run_id": run_id,
                    "run_at": run_at,
                    "db_type": db_type,
                    "db_name": db_name,
                    "table_name": report["table"],
                    "column_name": report.get("column", ""),
                    "dimension": report["dimension"],
                    "metric_name": report["dimension"],
                    "metric_value": report["score"],
                    "score": report["score"],
                    "issues": json.dumps(report.get("issues", [])),
                },
            )
        except Exception:
            logger.exception(
                "Failed to store profile result for %s.%s",
                report["table"], report.get("column", ""),
            )
    metadata_conn.commit()


def run_profiling(
    db_url: str,
    metadata_db_url: str | None = None,
    tables: list[str] | None = None,
    stale_threshold_hours: int = 24,
) -> dict[str, Any]:
    """Run the full profiling pipeline on a database.

    Connects to the target database, discovers tables, and runs all four
    profiling dimensions (completeness, uniqueness, consistency, timeliness).
    Results are optionally stored in a metadata database.

    Args:
        db_url: SQLAlchemy connection URL for the target database.
        metadata_db_url: Optional URL for the metadata database. If None,
            results are returned but not persisted.
        tables: Optional list of table names to profile. If None, all
            user tables are profiled.
        stale_threshold_hours: Hours after which data is considered stale.

    Returns:
        A dict containing the run metadata and all profiling reports.
    """
    run_id: str = str(uuid.uuid4())
    run_at: datetime = datetime.now(tz=timezone.utc)
    db_type: str = _detect_db_type(db_url)

    logger.info(
        "Starting profiling run %s on %s database",
        run_id, db_type,
    )

    engine: Engine = create_engine(db_url)
    all_reports: list[dict[str, Any]] = []
    table_summaries: dict[str, dict[str, Any]] = {}

    try:
        with engine.connect() as conn:
            # Discover tables
            target_tables = tables or _get_user_tables(engine, db_type)
            logger.info("Profiling %d tables: %s", len(target_tables), target_tables)

            for table_name in target_tables:
                logger.info("Profiling table: %s", table_name)
                columns = _get_table_columns(engine, table_name)

                # Run all 4 profilers
                completeness_reports = profile_completeness(
                    conn, table_name, columns, db_type
                )
                uniqueness_reports = profile_uniqueness(
                    conn, table_name, columns, db_type
                )
                consistency_reports = profile_consistency(
                    conn, table_name, columns, db_type
                )
                timeliness_reports = profile_timeliness(
                    conn, table_name, columns, db_type, stale_threshold_hours
                )

                table_reports = (
                    completeness_reports
                    + uniqueness_reports
                    + consistency_reports
                    + timeliness_reports
                )
                all_reports.extend(table_reports)

                # Calculate table-level summary
                dimension_scores: dict[str, list[float]] = {}
                for report in table_reports:
                    dim = report["dimension"]
                    dimension_scores.setdefault(dim, []).append(report["score"])

                avg_scores = {
                    dim: round(sum(scores) / len(scores), 2)
                    for dim, scores in dimension_scores.items()
                    if scores
                }
                overall_score = (
                    round(sum(avg_scores.values()) / len(avg_scores), 2)
                    if avg_scores
                    else 0.0
                )

                total_issues = sum(
                    len(r.get("issues", [])) for r in table_reports
                )

                table_summaries[table_name] = {
                    "dimension_scores": avg_scores,
                    "overall_score": overall_score,
                    "total_issues": total_issues,
                    "columns_profiled": len(columns),
                }

                logger.info(
                    "Table %s: overall_score=%.2f, issues=%d",
                    table_name, overall_score, total_issues,
                )

    finally:
        engine.dispose()

    # Store results in metadata database if configured
    if metadata_db_url:
        try:
            # Extract db_name from the URL
            db_name = db_url.rsplit("/", 1)[-1] if "/" in db_url else "unknown"
            meta_engine = create_engine(metadata_db_url)
            with meta_engine.connect() as meta_conn:
                _store_profile_results(
                    meta_conn, run_id, run_at, db_type, db_name, all_reports
                )
                logger.info("Stored %d profile results in metadata DB", len(all_reports))
            meta_engine.dispose()
        except Exception:
            logger.exception("Failed to store results in metadata database")

    result: dict[str, Any] = {
        "run_id": run_id,
        "run_at": run_at.isoformat(),
        "db_type": db_type,
        "tables_profiled": len(table_summaries),
        "total_reports": len(all_reports),
        "table_summaries": table_summaries,
        "reports": all_reports,
    }

    logger.info(
        "Profiling run %s complete: %d tables, %d reports",
        run_id, len(table_summaries), len(all_reports),
    )

    return result
