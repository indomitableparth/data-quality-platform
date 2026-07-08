#!/usr/bin/env python3
"""Load a Kaggle dataset (or any CSV) into the profiling pipeline.

Usage:
    python scripts/load_kaggle.py --file dataset.csv
    python scripts/load_kaggle.py --file dataset.csv --table-name my_table
    python scripts/load_kaggle.py --kaggle olist/brazilian-ecommerce
"""

from __future__ import annotations

import argparse
import csv
import logging
import os
import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("load_kaggle")


def csv_to_sqlite(csv_path: str, db_path: str, table_name: str) -> None:
    """Load a CSV file into a SQLite table."""
    import pandas as pd

    logger.info("Reading %s...", csv_path)
    df = pd.read_csv(csv_path)
    logger.info("  %d rows, %d columns", len(df), len(df.columns))
    logger.info("  Columns: %s", list(df.columns))

    conn = sqlite3.connect(db_path)
    df.to_sql(table_name, conn, if_exists="replace", index=False)
    conn.close()
    logger.info("Loaded into table '%s' in %s", table_name, db_path)


def run_pipeline(db_path: str, metadata_path: str) -> None:
    """Run profiling + anomaly detection + dashboard."""
    from src.profiler.engine import run_profiling
    from src.anomalies.detector import detect_anomalies

    db_url = f"sqlite:///{db_path}"
    meta_url = f"sqlite:///{metadata_path}"

    logger.info("\n--- Profiling ---\n")
    result = run_profiling(db_url=db_url, metadata_db_url=meta_url)

    for t, s in result["table_summaries"].items():
        logger.info("  %s: overall=%.1f%%, issues=%d", t, s["overall_score"], s["total_issues"])

    logger.info("\n--- Detecting Anomalies ---\n")
    anomalies = detect_anomalies(profiling_result=result, db_url=db_url, metadata_db_url=meta_url)
    logger.info("  %d anomalies detected", len(anomalies))

    for a in anomalies:
        logger.info("  [%s] %s: %s", a["severity"].upper(), a["anomaly_type"], a["description"][:80])

    api_key = os.getenv("OPENROUTER_API_KEY", "") or os.getenv("GEMINI_API_KEY", "")
    if api_key and anomalies:
        from src.llm.remediator import enrich_anomalies_with_rca
        anomalies = enrich_anomalies_with_rca(anomalies=anomalies, metadata_db_url=meta_url)
        logger.info("RCA complete for %d anomalies", len(anomalies))

    logger.info("\n--- Starting Dashboard ---\n")
    os.environ["METADATA_DB_URL"] = meta_url
    import uvicorn
    uvicorn.run("src.dashboard.app:app", host="127.0.0.1", port=8000, log_level="info")


def ensure_metadata_db(path: str) -> None:
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS dq_profile_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL, run_at TEXT NOT NULL,
            db_type TEXT NOT NULL, db_name TEXT NOT NULL,
            table_name TEXT NOT NULL, column_name TEXT,
            dimension TEXT NOT NULL, metric_name TEXT NOT NULL,
            metric_value REAL, score REAL, issues TEXT
        );
        CREATE TABLE IF NOT EXISTS dq_anomalies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL, detected_at TEXT NOT NULL,
            db_name TEXT NOT NULL, table_name TEXT NOT NULL,
            column_name TEXT, anomaly_type TEXT NOT NULL,
            severity TEXT NOT NULL, description TEXT,
            metric_value REAL, historical_average REAL,
            sql_check_query TEXT, rca_root_cause TEXT,
            rca_confidence REAL, rca_remediation TEXT, rca_sql_fix TEXT
        );
    """)
    conn.commit()
    conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Load a dataset into the DataGuard profiling pipeline")
    parser.add_argument("--file", help="Path to CSV file")
    parser.add_argument("--table-name", default="data", help="Target table name (default: 'data')")
    parser.add_argument("--kaggle", help="Kaggle dataset name (e.g., olist/brazilian-ecommerce)")
    args = parser.parse_args()

    project = PROJECT_ROOT
    db_path = str(project / "kaggle_target.db")
    meta_path = str(project / "kaggle_metadata.db")

    if args.file:
        csv_to_sqlite(args.file, db_path, args.table_name)
    elif args.kaggle:
        logger.info("Kaggle download requires 'kagglehub' library.")
        logger.info("  pip install kagglehub")
        logger.info("Then: python scripts/load_kaggle.py --kaggle %s", args.kaggle)
        sys.exit(1)
    else:
        parser.print_help()
        sys.exit(1)

    ensure_metadata_db(meta_path)
    run_pipeline(db_path, meta_path)


if __name__ == "__main__":
    main()
