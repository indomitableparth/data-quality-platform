from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import create_engine, text

logger = logging.getLogger(__name__)


class MetadataDB:
    """Queries the PostgreSQL metadata database for dashboard data."""

    def __init__(self, db_url: str) -> None:
        self.db_url = db_url
        self._engine = create_engine(db_url)

    def get_overview_stats(self) -> dict[str, Any]:
        overall = 0.0
        tables_count = 0
        active_anomalies = 0
        rules_triggered_today = 0
        try:
            with self._engine.connect() as conn:
                score = conn.execute(
                    text("SELECT COALESCE(AVG(score), 0) FROM dq_profile_runs")
                ).scalar()
                overall = round(float(score), 1) if score else 0.0

                tables_count = conn.execute(
                    text("SELECT COUNT(DISTINCT table_name) FROM dq_profile_runs")
                ).scalar() or 0

                active_anomalies = conn.execute(
                    text(
                        "SELECT COUNT(*) FROM dq_anomalies "
                        "WHERE severity IN ('critical', 'medium')"
                    )
                ).scalar() or 0

                if "sqlite" in self.db_url:
                    interval_sql = (
                        "SELECT COUNT(DISTINCT anomaly_type) FROM dq_anomalies "
                        "WHERE detected_at >= datetime('now', '-24 hours')"
                    )
                else:
                    interval_sql = (
                        "SELECT COUNT(DISTINCT anomaly_type) FROM dq_anomalies "
                        "WHERE detected_at >= NOW() - INTERVAL '24 hours'"
                    )
                rules_triggered_today = conn.execute(
                    text(interval_sql)
                ).scalar() or 0
        except Exception:
            logger.exception("Failed to fetch overview stats")
        return {
            "overall_quality_score": overall,
            "tables_monitored": tables_count,
            "active_anomalies": active_anomalies,
            "rules_triggered_today": rules_triggered_today,
        }

    def get_table_health(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        try:
            with self._engine.connect() as conn:
                result = conn.execute(
                    text(
                        "SELECT table_name, dimension, AVG(score) AS avg_score "
                        "FROM dq_profile_runs "
                        "GROUP BY table_name, dimension "
                        "ORDER BY table_name, dimension"
                    )
                ).fetchall()

                table_map: dict[str, dict[str, float]] = {}
                for table_name, dimension, avg_score in result:
                    table_map.setdefault(table_name, {})[dimension] = round(
                        float(avg_score), 1
                    )

                for table_name, dims in table_map.items():
                    scores = dims.values()
                    overall = round(sum(scores) / len(scores), 1) if scores else 0.0
                    status = (
                        "healthy"
                        if overall >= 90
                        else "warning" if overall >= 70 else "critical"
                    )
                    rows.append({
                        "table_name": table_name,
                        "overall": overall,
                        "completeness": dims.get("completeness", 0),
                        "uniqueness": dims.get("uniqueness", 0),
                        "consistency": dims.get("consistency", 0),
                        "timeliness": dims.get("timeliness", 0),
                        "status": status,
                    })
        except Exception:
            logger.exception("Failed to fetch table health")
        return rows

    def get_anomalies(
        self,
        severity: str | None = None,
        table: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        rows: list[dict[str, Any]] = []
        total = 0
        try:
            with self._engine.connect() as conn:
                conditions = ["1=1"]
                params: dict[str, Any] = {
                    "limit": limit,
                    "offset": offset,
                }
                if severity:
                    conditions.append("severity = :severity")
                    params["severity"] = severity
                if table:
                    conditions.append("table_name = :table_name")
                    params["table_name"] = table

                where_clause = " AND ".join(conditions)

                count_sql = f"SELECT COUNT(*) FROM dq_anomalies WHERE {where_clause}"
                total = conn.execute(text(count_sql), params).scalar() or 0

                sql = (
                    f"SELECT id, run_id, detected_at, db_name, table_name, "
                    f"column_name, anomaly_type, severity, description, "
                    f"metric_value, historical_average, sql_check_query, "
                    f"rca_root_cause, rca_confidence, rca_remediation, rca_sql_fix "
                    f"FROM dq_anomalies WHERE {where_clause} "
                    f"ORDER BY detected_at DESC LIMIT :limit OFFSET :offset"
                )
                result = conn.execute(text(sql), params).fetchall()
                for row in result:
                    rows.append({
                        "id": row[0],
                        "run_id": row[1],
                        "detected_at": str(row[2]),
                        "db_name": row[3],
                        "table_name": row[4],
                        "column_name": row[5] or "",
                        "anomaly_type": row[6],
                        "severity": row[7],
                        "description": row[8] or "",
                        "metric_value": float(row[9]) if row[9] else 0,
                        "historical_average": float(row[10]) if row[10] else 0,
                        "sql_check_query": row[11] or "",
                        "rca_root_cause": row[12] or "",
                        "rca_confidence": float(row[13]) if row[13] else 0,
                        "rca_remediation": row[14] or "",
                        "rca_sql_fix": row[15] or "",
                    })
        except Exception:
            logger.exception("Failed to fetch anomalies")
        return rows, total

    def get_recent_anomaly_feed(self, limit: int = 5) -> list[dict[str, Any]]:
        anomalies, _ = self.get_anomalies(limit=limit, offset=0)
        return anomalies

    def get_profile_runs_history(
        self, limit: int = 20, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]:
        rows: list[dict[str, Any]] = []
        total = 0
        try:
            with self._engine.connect() as conn:
                total = (
                    conn.execute(
                        text("SELECT COUNT(*) FROM dq_profile_runs")
                    ).scalar()
                    or 0
                )
                result = conn.execute(
                    text(
                        "SELECT id, run_id, run_at, db_type, db_name, "
                        "table_name, column_name, dimension, metric_name, "
                        "metric_value, score, issues "
                        "FROM dq_profile_runs "
                        "ORDER BY run_at DESC LIMIT :limit OFFSET :offset"
                    ),
                    {"limit": limit, "offset": offset},
                ).fetchall()
                for row in result:
                    rows.append({
                        "id": row[0],
                        "run_id": row[1][:8] + "...",
                        "run_at": str(row[2]),
                        "db_type": row[3],
                        "db_name": row[4],
                        "table_name": row[5],
                        "column_name": row[6] or "",
                        "dimension": row[7],
                        "metric_name": row[8],
                        "metric_value": float(row[9]) if row[9] else 0,
                        "score": float(row[10]) if row[10] else 0,
                        "issues": str(row[11]) if row[11] else "[]",
                    })
        except Exception:
            logger.exception("Failed to fetch profile runs history")
        return rows, total

    def get_severity_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {"critical": 0, "medium": 0, "low": 0}
        try:
            with self._engine.connect() as conn:
                result = conn.execute(
                    text(
                        "SELECT severity, COUNT(*) AS cnt "
                        "FROM dq_anomalies GROUP BY severity"
                    )
                ).fetchall()
                for severity, cnt in result:
                    counts[severity] = cnt
        except Exception:
            logger.exception("Failed to fetch severity counts")
        return counts

    def get_anomaly_type_counts(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        try:
            with self._engine.connect() as conn:
                result = conn.execute(
                    text(
                        "SELECT anomaly_type, COUNT(*) AS cnt "
                        "FROM dq_anomalies GROUP BY anomaly_type ORDER BY cnt DESC"
                    )
                ).fetchall()
                for anomaly_type, cnt in result:
                    rows.append({"type": anomaly_type, "count": cnt})
        except Exception:
            logger.exception("Failed to fetch anomaly type counts")
        return rows

    def close(self) -> None:
        self._engine.dispose()
