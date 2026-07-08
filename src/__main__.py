"""CLI entry point for the Data Quality Platform.

Usage:
    python -m src run --db postgresql://test:test@localhost:5432/test
    python -m src run --db postgresql://... --metadata-db postgresql://...
"""
from __future__ import annotations

import json
import logging
import os
import sys
from typing import Any

import click
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure structured logging
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("dq_platform")


@click.group()
def cli() -> None:
    """AI-Driven Data Quality & Anomaly Detection Platform."""
    pass


@cli.command()
@click.option(
    "--db",
    required=True,
    help="Target database URL (e.g., postgresql://user:pass@host:port/dbname)",
)
@click.option(
    "--metadata-db",
    default=None,
    help="Metadata database URL for storing results. Defaults to target DB.",
)
@click.option(
    "--tables",
    default=None,
    help="Comma-separated list of tables to profile. Defaults to all user tables.",
)
@click.option(
    "--stale-hours",
    default=24,
    type=int,
    help="Hours after which data is considered stale.",
)
@click.option(
    "--output",
    default=None,
    help="Output file path for the JSON report.",
)
@click.option(
    "--skip-rca",
    is_flag=True,
    default=False,
    help="Skip LLM root cause analysis.",
)
def run(
    db: str,
    metadata_db: str | None,
    tables: str | None,
    stale_hours: int,
    output: str | None,
    skip_rca: bool,
) -> None:
    """Run the full data quality profiling pipeline.

    Connects to the target database, profiles all tables across 4 quality
    dimensions, detects anomalies, and optionally performs LLM root cause analysis.
    """
    from src.anomalies.detector import detect_anomalies
    from src.llm.remediator import enrich_anomalies_with_rca, generate_remediation_report
    from src.profiler.engine import run_profiling

    # Resolve metadata DB
    effective_metadata_db = metadata_db or os.getenv("METADATA_DB_URL") or db
    table_list = tables.split(",") if tables else None

    logger.info("=" * 70)
    logger.info("🔍 DATA QUALITY PROFILING PIPELINE")
    logger.info("=" * 70)
    logger.info("Target DB: %s", db)
    logger.info("Metadata DB: %s", effective_metadata_db)
    logger.info("Tables: %s", table_list or "all")
    logger.info("Stale threshold: %dh", stale_hours)
    logger.info("")

    # Step 1: Run profilers
    logger.info("📊 Step 1/3: Running profilers...")
    profiling_result = run_profiling(
        db_url=db,
        metadata_db_url=effective_metadata_db,
        tables=table_list,
        stale_threshold_hours=stale_hours,
    )

    logger.info(
        "  ✅ Profiled %d tables, generated %d reports",
        profiling_result["tables_profiled"],
        profiling_result["total_reports"],
    )

    # Print table summaries
    for table_name, summary in profiling_result["table_summaries"].items():
        logger.info(
            "  📋 %s: overall=%.1f%% | completeness=%.1f%% | "
            "uniqueness=%.1f%% | consistency=%.1f%% | timeliness=%.1f%% | issues=%d",
            table_name,
            summary["overall_score"],
            summary["dimension_scores"].get("completeness", 0),
            summary["dimension_scores"].get("uniqueness", 0),
            summary["dimension_scores"].get("consistency", 0),
            summary["dimension_scores"].get("timeliness", 0),
            summary["total_issues"],
        )

    logger.info("")

    # Step 2: Detect anomalies
    logger.info("🔎 Step 2/3: Detecting anomalies...")
    anomalies = detect_anomalies(
        profiling_result=profiling_result,
        db_url=db,
        metadata_db_url=effective_metadata_db,
    )

    logger.info("  ✅ Detected %d anomalies", len(anomalies))

    for anomaly in anomalies:
        severity_icon = {
            "critical": "🔴",
            "medium": "🟡",
            "low": "🟢",
        }.get(anomaly.get("severity", "low"), "⚪")
        logger.info(
            "  %s [%s] %s: %s",
            severity_icon,
            anomaly.get("severity", "unknown").upper(),
            anomaly.get("anomaly_type", "unknown"),
            anomaly.get("description", ""),
        )

    logger.info("")

    # Step 3: LLM Root Cause Analysis
    if not skip_rca and anomalies:
        logger.info("🤖 Step 3/3: Running LLM Root Cause Analysis...")
        anomalies = enrich_anomalies_with_rca(
            anomalies=anomalies,
            metadata_db_url=effective_metadata_db,
        )
        logger.info("  ✅ RCA complete for %d anomalies", len(anomalies))
        logger.info("")

        # Print remediation report
        report_text = generate_remediation_report(anomalies)
        logger.info("📝 Remediation Report:")
        for line in report_text.split("\n"):
            logger.info("  %s", line)
    elif not anomalies:
        logger.info("✅ Step 3/3: No anomalies to analyze")
    else:
        logger.info("⏭️  Step 3/3: Skipping RCA (--skip-rca flag)")

    logger.info("")
    logger.info("=" * 70)
    logger.info("✅ PIPELINE COMPLETE")
    logger.info("=" * 70)

    # Save output file if requested
    if output:
        result_output: dict[str, Any] = {
            "profiling": {
                "run_id": profiling_result["run_id"],
                "run_at": profiling_result["run_at"],
                "db_type": profiling_result["db_type"],
                "tables_profiled": profiling_result["tables_profiled"],
                "table_summaries": profiling_result["table_summaries"],
            },
            "anomalies": anomalies,
        }
        with open(output, "w", encoding="utf-8") as f:
            json.dump(result_output, f, indent=2, default=str)
        logger.info("Results written to %s", output)


@cli.command()
@click.option(
    "--host",
    default="127.0.0.1",
    help="Host to bind the dashboard server to.",
)
@click.option(
    "--port",
    default=8000,
    type=int,
    help="Port to bind the dashboard server to.",
)
@click.option(
    "--reload/--no-reload",
    default=False,
    help="Enable auto-reload on file changes (development).",
)
def serve(host: str, port: int, reload: bool) -> None:
    """Start the DataGuard FastAPI dashboard server.

    Launches a Uvicorn server hosting the DataGuard web UI at the given
    host and port.
    """
    import uvicorn

    logger.info("=" * 70)
    logger.info("📊 DATAGUARD DASHBOARD")
    logger.info("=" * 70)
    logger.info("Starting dashboard server at http://%s:%d", host, port)
    logger.info("API docs at http://%s:%d/docs", host, port)
    logger.info("Press Ctrl+C to stop.")
    logger.info("")

    uvicorn.run(
        "src.dashboard.app:app",
        host=host,
        port=port,
        reload=reload,
        log_level=os.getenv("LOG_LEVEL", "info").lower(),
    )


if __name__ == "__main__":
    cli()
