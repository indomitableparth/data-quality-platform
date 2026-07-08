from __future__ import annotations

from typing import Any


class AnomalyRow:
    def __init__(self, data: dict[str, Any]) -> None:
        self.id: int = data.get("id", 0)
        self.run_id: str = data.get("run_id", "")
        self.detected_at: str = data.get("detected_at", "")
        self.table_name: str = data.get("table_name", "")
        self.column_name: str = data.get("column_name", "")
        self.anomaly_type: str = data.get("anomaly_type", "")
        self.severity: str = data.get("severity", "low")
        self.description: str = data.get("description", "")
        self.metric_value: float = data.get("metric_value", 0)
        self.historical_average: float = data.get("historical_average", 0)
        self.sql_check_query: str = data.get("sql_check_query", "")
        self.rca_root_cause: str = data.get("rca_root_cause", "")
        self.rca_confidence: float = data.get("rca_confidence", 0)
        self.rca_remediation: str = data.get("rca_remediation", "")
        self.rca_sql_fix: str = data.get("rca_sql_fix", "")

    @property
    def severity_color(self) -> str:
        return {"critical": "error", "medium": "orange-500", "low": "primary"}.get(
            self.severity, "primary"
        )

    @property
    def severity_label(self) -> str:
        return {"critical": "Critical", "medium": "Warning", "low": "Info"}.get(
            self.severity, "Info"
        )

    @property
    def status_badge(self) -> str:
        if self.rca_remediation:
            return "Resolved" if self.rca_confidence > 0.8 else "Investigating"
        return "Open"

    @property
    def rca_confidence_pct(self) -> str:
        return f"{self.rca_confidence:.0%}"


class TableHealthRow:
    def __init__(self, data: dict[str, Any]) -> None:
        self.table_name: str = data.get("table_name", "")
        self.overall: float = data.get("overall", 0)
        self.completeness: float = data.get("completeness", 0)
        self.uniqueness: float = data.get("uniqueness", 0)
        self.consistency: float = data.get("consistency", 0)
        self.timeliness: float = data.get("timeliness", 0)
        self.status: str = data.get("status", "warning")

    @property
    def status_label(self) -> str:
        return {"healthy": "Healthy", "warning": "Warning", "critical": "Critical"}.get(
            self.status, "Warning"
        )

    @property
    def status_color(self) -> str:
        return {"healthy": "green", "warning": "yellow", "critical": "red"}.get(
            self.status, "yellow"
        )


class ProfileRunRow:
    def __init__(self, data: dict[str, Any]) -> None:
        self.id: int = data.get("id", 0)
        self.run_id: str = data.get("run_id", "")
        self.run_at: str = data.get("run_at", "")
        self.db_type: str = data.get("db_type", "")
        self.db_name: str = data.get("db_name", "")
        self.table_name: str = data.get("table_name", "")
        self.column_name: str = data.get("column_name", "")
        self.dimension: str = data.get("dimension", "")
        self.metric_name: str = data.get("metric_name", "")
        self.metric_value: float = data.get("metric_value", 0)
        self.score: float = data.get("score", 0)
        self.issues: str = data.get("issues", "[]")

    @property
    def score_color(self) -> str:
        if self.score >= 90:
            return "green"
        elif self.score >= 70:
            return "yellow"
        return "red"
