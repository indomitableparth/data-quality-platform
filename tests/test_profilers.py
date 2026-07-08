"""Unit tests for the profiling engine modules."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from sqlalchemy.engine import Connection

from src.profiler.completeness import profile_completeness
from src.profiler.consistency import profile_consistency
from src.profiler.engine import run_profiling
from src.profiler.timeliness import profile_timeliness
from src.profiler.uniqueness import profile_uniqueness


@pytest.fixture
def mock_conn():
    """Fixture for a mocked SQLAlchemy connection."""
    conn = MagicMock(spec=Connection)
    return conn


def test_profile_completeness_empty_table(mock_conn):
    """Test completeness profiler on an empty table."""
    # Mock COUNT(*) to return 0
    mock_result = MagicMock()
    mock_result.scalar.return_value = 0
    mock_conn.execute.return_value = mock_result

    reports = profile_completeness(mock_conn, "test_table", [{"name": "col1"}])
    assert len(reports) == 0


def test_profile_completeness_success(mock_conn):
    """Test completeness profiler logic with rows."""
    # First query (COUNT(*)): returns 10
    # Second query (IS NULL): returns 2
    mock_result_total = MagicMock()
    mock_result_total.scalar.return_value = 10
    
    mock_result_null = MagicMock()
    mock_result_null.scalar.return_value = 2

    mock_conn.execute.side_effect = [mock_result_total, mock_result_null]

    columns = [{"name": "email", "type": "VARCHAR(255)"}]
    reports = profile_completeness(mock_conn, "users", columns)

    assert len(reports) == 1
    report = reports[0]
    assert report["dimension"] == "completeness"
    assert report["table"] == "users"
    assert report["column"] == "email"
    assert report["score"] == 80.0
    assert report["metrics"]["null_count"] == 2
    assert len(report["issues"]) == 1


def test_profile_uniqueness(mock_conn):
    """Test uniqueness profiler logic."""
    mock_total = MagicMock()
    mock_total.scalar.return_value = 10

    mock_distinct = MagicMock()
    mock_distinct.scalar.return_value = 8

    mock_non_null = MagicMock()
    mock_non_null.scalar.return_value = 10

    # For top duplicates query
    mock_dupes = MagicMock()
    mock_dupes.fetchall.return_value = [("dup@example.com", 2)]

    mock_conn.execute.side_effect = [mock_total, mock_distinct, mock_non_null, mock_dupes]

    columns = [{"name": "email", "type": "VARCHAR(255)"}]
    reports = profile_uniqueness(mock_conn, "users", columns, db_type="postgresql")

    assert len(reports) == 1
    report = reports[0]
    assert report["dimension"] == "uniqueness"
    assert report["score"] == 80.0
    assert report["metrics"]["distinct_count"] == 8
    assert report["metrics"]["duplicate_count"] == 2
    assert len(report["issues"]) == 1
    assert report["issues"][0]["top_duplicates"][0]["value"] == "dup@example.com"


def test_profile_consistency_numeric(mock_conn):
    """Test consistency profiling for numeric range breach."""
    mock_total = MagicMock()
    mock_total.scalar.return_value = 10

    # Stats result return (min, max, avg)
    mock_stats = MagicMock()
    mock_stats.fetchone.return_value = (-5.0, 100.0, 45.0)

    # Negative count query
    mock_neg = MagicMock()
    mock_neg.scalar.return_value = 2

    mock_conn.execute.side_effect = [mock_total, mock_stats, mock_neg]

    columns = [{"name": "price", "type": "NUMERIC(10,2)"}]
    reports = profile_consistency(mock_conn, "products", columns)

    assert len(reports) == 1
    report = reports[0]
    assert report["dimension"] == "consistency"
    assert report["score"] == 80.0
    assert len(report["issues"]) == 1
    assert report["issues"][0]["subtype"] == "negative_values"


def test_profile_consistency_email(mock_conn):
    """Test consistency profiling for email format."""
    mock_total = MagicMock()
    mock_total.scalar.return_value = 10

    # Non null count
    mock_non_null = MagicMock()
    mock_non_null.scalar.return_value = 10

    # Invalid count
    mock_invalid = MagicMock()
    mock_invalid.scalar.return_value = 1

    mock_conn.execute.side_effect = [mock_total, mock_non_null, mock_invalid]

    columns = [{"name": "email", "type": "VARCHAR(255)"}]
    reports = profile_consistency(mock_conn, "users", columns, db_type="postgresql")

    assert len(reports) == 1
    report = reports[0]
    assert report["dimension"] == "consistency"
    assert report["score"] == 90.0
    assert len(report["issues"]) == 1
    assert report["issues"][0]["subtype"] == "invalid_email"


def test_profile_timeliness(mock_conn):
    """Test timeliness profiler logic."""
    mock_total = MagicMock()
    mock_total.scalar.return_value = 10

    # Min/max timestamp
    mock_stats = MagicMock()
    now = datetime.now(tz=timezone.utc)
    mock_stats.fetchone.return_value = (now - timedelta(days=2), now)

    # Future count
    mock_future = MagicMock()
    mock_future.scalar.return_value = 0

    mock_conn.execute.side_effect = [mock_total, mock_stats, mock_future]

    columns = [{"name": "created_at", "type": "TIMESTAMP"}]
    reports = profile_timeliness(mock_conn, "orders", columns, stale_threshold_hours=24)

    assert len(reports) == 1
    report = reports[0]
    assert report["dimension"] == "timeliness"
    assert report["metrics"]["is_stale"] is False
    assert report["score"] == 100.0


def test_profile_timeliness_stale(mock_conn):
    """Test timeliness profiler logic when data is stale."""
    mock_total = MagicMock()
    mock_total.scalar.return_value = 10

    # Min/max timestamp (max is 3 days ago, which is > 24h threshold)
    mock_stats = MagicMock()
    now = datetime.now(tz=timezone.utc)
    mock_stats.fetchone.return_value = (now - timedelta(days=5), now - timedelta(days=3))

    # Future count
    mock_future = MagicMock()
    mock_future.scalar.return_value = 0

    mock_conn.execute.side_effect = [mock_total, mock_stats, mock_future]

    columns = [{"name": "created_at", "type": "TIMESTAMP"}]
    reports = profile_timeliness(mock_conn, "orders", columns, stale_threshold_hours=24)

    assert len(reports) == 1
    report = reports[0]
    assert report["dimension"] == "timeliness"
    assert report["metrics"]["is_stale"] is True
    assert report["score"] == 70.0  # 100 - 30 staleness penalty
    assert len(report["issues"]) == 1
    assert report["issues"][0]["type"] == "stale_data"
