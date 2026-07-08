"""Unit tests for the profiling engine orchestrator."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.profiler.engine import _detect_db_type, run_profiling


def test_detect_db_type():
    """Test detecting db type from connection URL."""
    assert _detect_db_type("postgresql://localhost/test") == "postgresql"
    assert _detect_db_type("postgres://localhost/test") == "postgresql"
    assert _detect_db_type("mysql://localhost/test") == "mysql"
    assert _detect_db_type("sqlite:///test.db") == "unknown"


@patch("src.profiler.engine.create_engine")
@patch("src.profiler.engine._get_user_tables")
@patch("src.profiler.engine._get_table_columns")
@patch("src.profiler.engine.profile_completeness")
@patch("src.profiler.engine.profile_uniqueness")
@patch("src.profiler.engine.profile_consistency")
@patch("src.profiler.engine.profile_timeliness")
def test_run_profiling_success(
    mock_timeliness,
    mock_consistency,
    mock_uniqueness,
    mock_completeness,
    mock_get_cols,
    mock_get_tables,
    mock_create_engine,
):
    """Test running the full profiling orchestrator."""
    mock_engine = MagicMock()
    mock_create_engine.return_value = mock_engine
    
    mock_get_tables.return_value = ["customers"]
    mock_get_cols.return_value = [{"name": "id", "type": "INTEGER"}]
    
    mock_completeness.return_value = [{"dimension": "completeness", "table": "customers", "column": "id", "score": 100.0, "issues": []}]
    mock_uniqueness.return_value = [{"dimension": "uniqueness", "table": "customers", "column": "id", "score": 100.0, "issues": []}]
    mock_consistency.return_value = [{"dimension": "consistency", "table": "customers", "column": "id", "score": 100.0, "issues": []}]
    mock_timeliness.return_value = []

    res = run_profiling(
        db_url="postgresql://test:test@localhost:5432/test",
        metadata_db_url=None,
        tables=None,
    )

    assert res["tables_profiled"] == 1
    assert "customers" in res["table_summaries"]
    assert res["table_summaries"]["customers"]["overall_score"] == 100.0
