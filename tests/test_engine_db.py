"""Unit tests for the profiling engine database functions."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from src.profiler.engine import _store_profile_results


def test_store_profile_results_success():
    """Test storing profile results in the metadata DB is executed successfully."""
    mock_conn = MagicMock()
    reports = [
        {
            "table": "users",
            "column": "email",
            "dimension": "completeness",
            "score": 90.0,
            "issues": [],
        }
    ]

    _store_profile_results(
        mock_conn,
        run_id="run-123",
        run_at=datetime.now(tz=timezone.utc),
        db_type="postgresql",
        db_name="test_db",
        reports=reports,
    )

    assert mock_conn.execute.called
    assert mock_conn.commit.called
