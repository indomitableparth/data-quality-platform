from __future__ import annotations

import logging
import os
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from src.anomalies.rules import ANOMALY_RULES
from src.dashboard.database import MetadataDB
from src.dashboard.models import AnomalyRow, ProfileRunRow, TableHealthRow

load_dotenv()

logger = logging.getLogger(__name__)

app = FastAPI(title="DataGuard – Data Quality Platform")

static_dir = os.path.join(os.path.dirname(__file__), "static")
templates_dir = os.path.join(os.path.dirname(__file__), "templates")

app.mount("/static", StaticFiles(directory=static_dir), name="static")
templates = Jinja2Templates(directory=templates_dir)


def _get_db() -> MetadataDB:
    db_url = os.getenv(
        "METADATA_DB_URL", "postgresql://test:test@localhost:5432/test"
    )
    return MetadataDB(db_url)


@app.get("/", response_class=HTMLResponse)
async def overview(request: Request) -> HTMLResponse:
    db = _get_db()
    try:
        stats = db.get_overview_stats()
        table_health = [TableHealthRow(r) for r in db.get_table_health()]
        anomaly_feed = [AnomalyRow(r) for r in db.get_recent_anomaly_feed(5)]
    finally:
        db.close()

    return templates.TemplateResponse(
        request,
        "overview.html",
        {
            "stats": stats,
            "table_health": table_health,
            "anomaly_feed": anomaly_feed,
            "active_page": "overview",
        },
    )


@app.get("/anomalies", response_class=HTMLResponse)
async def anomalies(
    request: Request,
    severity: str | None = Query(default=None),
    table: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
) -> HTMLResponse:
    db = _get_db()
    limit = 20
    offset = (page - 1) * limit
    try:
        rows, total = db.get_anomalies(
            severity=severity, table=table, limit=limit, offset=offset
        )
        anomaly_rows = [AnomalyRow(r) for r in rows]
        severity_counts = db.get_severity_counts()
        type_counts_raw = db.get_anomaly_type_counts()
        type_counts = {t["type"]: t["count"] for t in type_counts_raw}
        total_pages = max(1, (total + limit - 1) // limit)
    finally:
        db.close()

    available_tables = list(
        {r.table_name for r in anomaly_rows}
    )

    return templates.TemplateResponse(
        request,
        "anomalies.html",
        {
            "anomalies": anomaly_rows,
            "severity_counts": severity_counts,
            "type_counts": type_counts,
            "total": total,
            "page": page,
            "total_pages": total_pages,
            "current_severity": severity or "all",
            "current_table": table or "all",
            "available_tables": available_tables,
            "active_page": "anomalies",
        },
    )


@app.get("/data-sources", response_class=HTMLResponse)
async def data_sources(request: Request) -> HTMLResponse:
    db = _get_db()
    try:
        stats = db.get_overview_stats()
        table_health = db.get_table_health()
        total_tables = sum(1 for _ in table_health)

        tables_list = [h["table_name"] for h in table_health]
        db_url = os.getenv("METADATA_DB_URL", "")
        db_type = "SQLite" if "sqlite" in db_url else "PostgreSQL"

        sources = [{
            "name": "Local Database",
            "type": db_type,
            "version": "",
            "location": "Local File",
            "tables": total_tables,
            "tables_list": tables_list,
            "last_sync": "Live",
            "status": "Operational" if total_tables > 0 else "No Data",
            "icon_color": "#044F5E",
        }]
    finally:
        db.close()

    return templates.TemplateResponse(
        request,
        "data_sources.html",
        {
            "sources": sources,
            "total_tables": total_tables,
            "active_connections": len(sources),
            "active_page": "data_sources",
        },
    )


@app.get("/quality-rules", response_class=HTMLResponse)
async def quality_rules(request: Request) -> HTMLResponse:
    db = _get_db()
    try:
        table_health = db.get_table_health()
        severity_counts = db.get_severity_counts()
    finally:
        db.close()

    rules = []
    for anomaly_type, rule in ANOMALY_RULES.items():
        pass_rate = 100.0
        status = "healthy"
        failures = 0
        for th in table_health:
            if th.get("consistency", 100) < 90 or th.get("completeness", 100) < 90:
                failures += 1

        if failures > 0:
            pass_rate = max(
                0, 100 - (failures / max(len(table_health), 1)) * 100
            )
            pass_rate = round(pass_rate, 1)
            status = "critical" if pass_rate < 80 else "warning"

        rules.append({
            "name": rule.description[:40] + "..." if len(rule.description) > 40 else rule.description,
            "type": anomaly_type,
            "sql_template": rule.sql_check_template[:60] + "..." if len(rule.sql_check_template) > 60 else rule.sql_check_template,
            "severity": rule.default_severity.value,
            "pass_rate": pass_rate,
            "status": status,
        })

    return templates.TemplateResponse(
        request,
        "quality_rules.html",
        {
            "rules": rules,
            "total_rules": len(rules),
            "avg_pass_rate": round(
                sum(r["pass_rate"] for r in rules) / max(len(rules), 1), 1
            ),
            "critical_failures": severity_counts.get("critical", 0),
            "active_page": "quality_rules",
        },
    )


@app.get("/audit-log", response_class=HTMLResponse)
async def audit_log(
    request: Request, page: int = Query(default=1, ge=1)
) -> HTMLResponse:
    db = _get_db()
    limit = 20
    offset = (page - 1) * limit
    try:
        rows, total = db.get_profile_runs_history(limit=limit, offset=offset)
        profile_rows = [ProfileRunRow(r) for r in rows]
        total_pages = max(1, (total + limit - 1) // limit)
    finally:
        db.close()

    return templates.TemplateResponse(
        request,
        "audit_log.html",
        {
            "entries": profile_rows,
            "total": total,
            "page": page,
            "total_pages": total_pages,
            "active_page": "audit_log",
        },
    )


@app.get("/settings", response_class=HTMLResponse)
async def settings(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "settings.html",
        {"active_page": "settings"},
    )


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}

