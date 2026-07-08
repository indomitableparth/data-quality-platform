"""Unit tests for the Gemini LLM integration modules."""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from src.llm.rca import analyze_root_cause
from src.llm.remediator import enrich_anomalies_with_rca, generate_remediation_report


def test_fallback_rca():
    """Test fallback root cause analysis when API is not configured."""
    anomaly = {
        "anomaly_type": "null_spike",
        "table_name": "customers",
        "column_name": "email",
        "severity": "medium",
        "description": "NULL spike detected: 36.4% nulls in 'email'",
        "metric_value": 0.364,
        "historical_average": 100.0,
        "sql_check_query": "SELECT COUNT(*) FROM customers WHERE email IS NULL",
    }

    # Force fallback by clearing environment key
    with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
        result = analyze_root_cause(anomaly)

    assert "root_cause" in result
    assert "confidence" in result
    assert "remediation_rule" in result
    assert "sql_fix_template" in result
    assert result["confidence"] > 0.0
    assert "customers" in result["sql_fix_template"]


def test_gemini_api_rca_success():
    """Test successful Gemini API response processing."""
    anomaly = {
        "anomaly_type": "range_breach",
        "table_name": "orders",
        "column_name": "price",
        "severity": "critical",
        "description": "Negative values in price",
        "metric_value": 2.0,
    }

    mock_response = MagicMock()
    mock_response.text = json.dumps({
        "root_cause": "Test root cause",
        "confidence": 0.95,
        "remediation_rule": "Test remediation",
        "sql_fix_template": "UPDATE orders SET price = 0 WHERE price < 0;",
    })

    with patch.dict("os.environ", {"GEMINI_API_KEY": "valid_key"}):
        with patch("google.generativeai.GenerativeModel") as mock_model_class:
            mock_model = MagicMock()
            mock_model.generate_content.return_value = mock_response
            mock_model_class.return_value = mock_model

            result = analyze_root_cause(anomaly)

            assert result["root_cause"] == "Test root cause"
            assert result["confidence"] == 0.95
            assert result["remediation_rule"] == "Test remediation"
            assert "price" in result["sql_fix_template"]


def test_enrich_anomalies_with_rca():
    """Test enriching list of anomalies with RCA results."""
    anomalies = [
        {
            "anomaly_type": "null_spike",
            "table_name": "customers",
            "column_name": "email",
        }
    ]

    with patch("src.llm.remediator.analyze_root_cause") as mock_analyze:
        mock_analyze.return_value = {
            "root_cause": "Test Cause",
            "confidence": 0.85,
            "remediation_rule": "Test Rule",
            "sql_fix_template": "Test SQL",
        }

        # Run without metadata DB update for unit test
        enriched = enrich_anomalies_with_rca(anomalies, metadata_db_url=None)

        assert len(enriched) == 1
        assert enriched[0]["rca_root_cause"] == "Test Cause"
        assert enriched[0]["rca_confidence"] == 0.85
        assert enriched[0]["rca_remediation"] == "Test Rule"
        assert enriched[0]["rca_sql_fix"] == "Test SQL"


def test_generate_remediation_report():
    """Test generating a markdown remediation report from anomalies."""
    anomalies = [
        {
            "anomaly_type": "fk_violation",
            "table_name": "orders",
            "column_name": "customer_id",
            "severity": "critical",
            "description": "Orphaned records",
            "rca_root_cause": "Deleted parents",
            "rca_confidence": 0.90,
            "rca_remediation": "Restore references",
            "rca_sql_fix": "DELETE FROM orders WHERE customer_id NOT IN (SELECT id FROM customers);",
        }
    ]

    report = generate_remediation_report(anomalies)
    assert "# Data Quality Remediation Report" in report
    assert "orders" in report
    assert "Restore references" in report
    assert "DELETE FROM orders" in report
