"""Unit tests for the anomaly detection modules and individual pattern detectors."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.engine import Connection

from src.anomalies.detector import (
    _detect_cardinality_shift,
    _detect_duplicate_surge,
    _detect_fk_violations,
    _detect_format_breach,
    _detect_future_timestamp,
    _detect_null_spike,
    _detect_range_breach,
    _detect_row_count_anomalies,
    _detect_schema_drift,
    _detect_score_anomaly,
    _detect_stale_data,
    _detect_zero_variance,
    detect_anomalies,
)
from src.anomalies.rules import Severity, get_rule, get_severity, get_sql_check


def test_get_severity():
    """Test get_severity maps thresholds to the correct Severity level."""
    rule = get_rule("null_spike")
    assert rule is not None
    assert get_severity(rule, 0.05) == Severity.LOW
    assert get_severity(rule, 0.15) == Severity.MEDIUM
    assert get_severity(rule, 0.35) == Severity.CRITICAL


def test_get_sql_check():
    """Test SQL query formatting helper."""
    sql = get_sql_check("null_spike", table="users", column="email")
    assert "FROM users" in sql
    assert "email IS NULL" in sql


def test_detect_null_spike():
    """Test null spike detector."""
    report = {
        "table": "users",
        "column": "email",
        "score": 80.0,
        "issues": [{"type": "null_values", "null_ratio": 0.20}],
    }
    # No history
    res = _detect_null_spike(report, [], "run123")
    assert res is not None
    assert res["anomaly_type"] == "null_spike"
    assert res["severity"] == "medium"
    assert "email" in res["description"]


def test_detect_duplicate_surge():
    """Test duplicate surge detector."""
    report = {
        "table": "users",
        "column": "email",
        "score": 90.0,
        "issues": [{"type": "duplicates", "duplicate_ratio": 0.10}],
    }
    res = _detect_duplicate_surge(report, [], "run123")
    assert res is not None
    assert res["anomaly_type"] == "duplicate_surge"
    assert res["severity"] == "medium"


def test_detect_range_breach():
    """Test range breach detector."""
    report = {
        "table": "products",
        "column": "price",
        "issues": [{"type": "range_breach", "subtype": "negative_values", "negative_count": 3, "min_value": -10}],
    }
    res = _detect_range_breach(report, "run123")
    assert res is not None
    assert res["anomaly_type"] == "range_breach"
    assert res["severity"] == "medium"


def test_detect_future_timestamp():
    """Test future timestamp detector."""
    report = {
        "table": "orders",
        "column": "ship_date",
        "issues": [{"type": "future_timestamps", "future_count": 2}],
    }
    res = _detect_future_timestamp(report, "run123")
    assert res is not None
    assert res["anomaly_type"] == "future_timestamp"
    assert res["severity"] == "medium"


def test_detect_stale_data():
    """Test stale data detector."""
    report = {
        "table": "orders",
        "column": "order_date",
        "issues": [{"type": "stale_data", "hours_since_latest": 36}],
    }
    res = _detect_stale_data(report, "run123")
    assert res is not None
    assert res["anomaly_type"] == "stale_timestamp"
    assert res["severity"] == "medium"


def test_detect_format_breach():
    """Test format breach detector."""
    report = {
        "table": "users",
        "column": "email",
        "issues": [{"type": "format_breach", "invalid_count": 5, "invalid_ratio": 0.08}],
    }
    res = _detect_format_breach(report, "run123")
    assert res is not None
    assert res["anomaly_type"] == "format_breach"


def test_detect_score_anomaly():
    """Test score anomaly detector (Z-score drop)."""
    report = {"table": "users", "column": "email", "score": 70.0}
    history = [98.0, 99.0, 97.0, 98.0]
    res = _detect_score_anomaly(report, history, "run123", "completeness_drop", "completeness")
    assert res is not None
    assert res["anomaly_type"] == "completeness_drop"
    assert res["severity"] == "critical"  # Z-score of 70 against avg 98 is very large negative


def test_detect_zero_variance():
    """Test zero variance detector."""
    report = {
        "table": "users",
        "column": "status",
        "metrics": {"distinct_count": 1, "total_rows": 100},
    }
    res = _detect_zero_variance(report, "run123")
    assert res is not None
    assert res["anomaly_type"] == "zero_variance"


def test_detect_cardinality_shift():
    """Test cardinality shift detector."""
    report = {"table": "users", "column": "category", "score": 50.0}
    history = [90.0, 92.0, 91.0]
    res = _detect_cardinality_shift(report, history, "run123")
    assert res is not None
    assert res["anomaly_type"] == "cardinality_shift"


def test_detect_schema_drift():
    """Test schema drift detector."""
    res = _detect_schema_drift(None, None, "run123", "users", [])
    assert res is not None
    assert res["anomaly_type"] == "schema_drift"


def test_detect_fk_violations():
    """Test foreign key violations detector."""
    mock_conn = MagicMock()
    mock_res = MagicMock()
    mock_res.scalar.return_value = 4
    mock_conn.execute.return_value = mock_res

    res = _detect_fk_violations(mock_conn, "run123", ["orders", "customers"])
    assert len(res) == 1
    assert res[0]["anomaly_type"] == "fk_violation"
    assert res[0]["metric_value"] == 4.0


def test_detect_row_count_anomalies():
    """Test row count anomalies (drops)."""
    mock_conn = MagicMock()
    mock_res = MagicMock()
    mock_res.scalar.return_value = 50  # current count
    mock_conn.execute.return_value = mock_res

    mock_metadata = MagicMock()
    mock_meta_res = MagicMock()
    mock_meta_res.fetchall.return_value = [(100.0,), (105.0,), (98.0,)]
    mock_metadata.execute.return_value = mock_meta_res

    res = _detect_row_count_anomalies(mock_conn, mock_metadata, "run123", "users")
    assert len(res) == 1
    assert res[0]["anomaly_type"] == "row_count_drop"
    assert res[0]["metric_value"] == 50.0
