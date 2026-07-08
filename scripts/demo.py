#!/usr/bin/env python3
"""One-click demo: seeds dirty Indian banking data, runs pipeline, launches dashboard.

Usage:
    python scripts/demo.py

Requires:
    pip install -r requirements.txt  (already done)
"""

from __future__ import annotations

import logging
import os
import sys
import webbrowser
from pathlib import Path

# Ensure the project root is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("demo")

BANNER = """
+--------------------------------------------------------------------+
|                         DATAGUARD DEMO                              |
|      AI-Powered Data Quality & Anomaly Detection Platform           |
|               Indian Banking & Finance Dataset                      |
+--------------------------------------------------------------------+
"""


def main() -> None:
    print(BANNER)

    # 1. Seed the dirty dataset
    from scripts.seed_data import generate

    target_db = str(PROJECT_ROOT / "demo_target.db")
    metadata_db = str(PROJECT_ROOT / "demo_metadata.db")

    # Remove old DBs if they exist
    for p in [target_db, metadata_db]:
        if os.path.exists(p):
            os.remove(p)

    summary = generate(target_db)
    print(summary)

    # 2. Create metadata tables in metadata DB
    import sqlite3

    meta_conn = sqlite3.connect(metadata_db)
    meta_conn.executescript("""
        CREATE TABLE IF NOT EXISTS dq_profile_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            run_at TEXT NOT NULL,
            db_type TEXT NOT NULL,
            db_name TEXT NOT NULL,
            table_name TEXT NOT NULL,
            column_name TEXT,
            dimension TEXT NOT NULL,
            metric_name TEXT NOT NULL,
            metric_value REAL,
            score REAL,
            issues TEXT
        );
        CREATE TABLE IF NOT EXISTS dq_anomalies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            detected_at TEXT NOT NULL,
            db_name TEXT NOT NULL,
            table_name TEXT NOT NULL,
            column_name TEXT,
            anomaly_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            description TEXT,
            metric_value REAL,
            historical_average REAL,
            sql_check_query TEXT,
            rca_root_cause TEXT,
            rca_confidence REAL,
            rca_remediation TEXT,
            rca_sql_fix TEXT
        );
    """)
    meta_conn.commit()
    meta_conn.close()
    logger.info("Metadata tables created in %s", metadata_db)

    # 3. Run profiling
    print("\n--- Step 1/3: Profiling target database ---\n")
    target_url = f"sqlite:///{target_db}"
    metadata_url = f"sqlite:///{metadata_db}"

    from src.profiler.engine import run_profiling

    result = run_profiling(
        db_url=target_url,
        metadata_db_url=metadata_url,
    )
    logger.info(
        "Profiled %d tables, %d reports generated",
        result["tables_profiled"],
        result["total_reports"],
    )

    for table_name, table_summary in result["table_summaries"].items():
        dims = table_summary["dimension_scores"]
        dim_str = " | ".join(f"{k}={v}%" for k, v in dims.items())
        logger.info(
            "  %s: overall=%.1f%% | %s | issues=%d",
            table_name,
            table_summary["overall_score"],
            dim_str,
            table_summary["total_issues"],
        )

    # 4. Detect anomalies
    print("\n--- Step 2/3: Detecting anomalies ---\n")
    from src.anomalies.detector import detect_anomalies

    anomalies = detect_anomalies(
        profiling_result=result,
        db_url=target_url,
        metadata_db_url=metadata_url,
    )
    logger.info("Detected %d anomalies", len(anomalies))

    for anomaly in anomalies:
        icon = {"critical": "!!", "medium": "! ", "low": "  "}.get(
            anomaly.get("severity", "low"), " -"
        )
        logger.info(
            "  %s [%s] %s: %s",
            icon,
            anomaly.get("severity", "").upper(),
            anomaly.get("anomaly_type", ""),
            anomaly.get("description", "")[:80],
        )

    # 5. Run RCA if API key available
    print("\n--- Step 3/3: Root Cause Analysis ---\n")
    api_key = os.getenv("OPENROUTER_API_KEY", "") or os.getenv("GEMINI_API_KEY", "")
    if api_key and anomalies:
        from src.llm.remediator import enrich_anomalies_with_rca, generate_remediation_report

        anomalies = enrich_anomalies_with_rca(
            anomalies=anomalies,
            metadata_db_url=metadata_url,
        )
        logger.info("RCA complete for %d anomalies", len(anomalies))
        report = generate_remediation_report(anomalies)
        print("\n-- Remediation Report --")
        for line in report.split("\n"):
            print(f"  {line}")
    elif anomalies:
        logger.info("No API key configured - using fallback RCA (no AI)")
    else:
        logger.info("No anomalies to analyze")

    # 6. Launch dashboard
    print("\n--- Launching Dashboard ---\n")
    os.environ["METADATA_DB_URL"] = metadata_url

    import uvicorn

    url = "http://127.0.0.1:8000"
    print(f"  Dashboard: {url}")
    print(f"  API docs:  {url}/docs")
    print("\n  Press Ctrl+C to stop.\n")

    webbrowser.open(url)
    uvicorn.run(
        "src.dashboard.app:app",
        host="127.0.0.1",
        port=8000,
        log_level="info",
    )


if __name__ == "__main__":
    main()
