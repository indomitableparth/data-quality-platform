"""Unit tests for the remediator database updates."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.llm.remediator import _update_anomalies_with_rca


@patch("src.llm.remediator.create_engine")
def test_update_anomalies_with_rca_success(mock_create_engine):
    """Test updating anomalies in the metadata DB is executed successfully."""
    mock_engine = MagicMock()
    mock_conn = MagicMock()
    mock_create_engine.return_value = mock_engine
    mock_engine.connect.return_value.__enter__.return_value = mock_conn

    anomalies = [
        {
            "run_id": "run-123",
            "table_name": "users",
            "column_name": "email",
            "anomaly_type": "null_spike",
            "rca_root_cause": "Missing upstream data",
            "rca_confidence": 0.8,
            "rca_remediation": "Add constraint",
            "rca_sql_fix": "UPDATE users SET email = 'N/A' WHERE email IS NULL;",
        }
    ]

    _update_anomalies_with_rca("postgresql://localhost/metadata", anomalies)

    assert mock_conn.execute.called
    assert mock_conn.commit.called
