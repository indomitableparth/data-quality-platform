# DataGuard - AI-Driven Data Quality & Anomaly Detection Platform

A production-grade data quality profiling and anomaly detection system with LLM-powered root cause analysis, built in Python.

## Features

- **Data Profiling Engine**: Connects to PostgreSQL and MySQL databases, profiles tables across 4 quality dimensions (completeness, uniqueness, consistency, timeliness)
- **Anomaly Detection**: 15+ anomaly pattern detectors including NULL spikes, duplicate surges, FK violations, range breaches, schema drift, row count drops, stale timestamps, and type mismatches
- **LLM Root Cause Analysis**: Integrates with Google Gemini API to interpret anomalies and suggest remediation in plain English
- **Streamlit Dashboard**: Interactive dashboard with quality gauges, anomaly timelines, and drill-down LLM explanations
- **AWS Lambda Deployment**: Lambda handler for scheduled profiling runs with S3 storage (LocalStack/moto compatible)

## Quick Start

### 1. Start test databases with sample data

```bash
docker-compose up -d
```

This starts PostgreSQL and MySQL instances pre-loaded with sample tables (`customers`, `orders`, `products`) containing known data quality anomalies.

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment

Copy `.env` and set your `GEMINI_API_KEY` (optional – the system provides fallback analysis without it):

```bash
# Edit .env with your settings
```

### 4. Run profiling

```bash
python -m src run --db postgresql://test:test@localhost:5432/test
```

### 5. Launch dashboard

```bash
streamlit run src/dashboard/app.py
```

## Architecture

```
┌─────────────┐     ┌──────────────┐     ┌────────────────┐
│  Target DB  │────▶│   Profiler   │────▶│  Metadata DB   │
│ (PG/MySQL)  │     │   Engine     │     │  (PostgreSQL)  │
└─────────────┘     └──────────────┘     └───────┬────────┘
                                                 │
                                    ┌────────────▼────────────┐
                                    │   Anomaly Detector      │
                                    │   (15+ pattern checks)  │
                                    └────────────┬────────────┘
                                                 │
                                    ┌────────────▼────────────┐
                                    │   Gemini LLM RCA        │
                                    │   (Root Cause Analysis)  │
                                    └────────────┬────────────┘
                                                 │
                                    ┌────────────▼────────────┐
                                    │   Streamlit Dashboard   │
                                    │   (Quality Scores, etc) │
                                    └─────────────────────────┘
```

## Project Structure

```
data-quality-platform/
├── src/
│   ├── profiler/          # Profiling engine (SQL-based)
│   │   ├── engine.py      # Orchestrator
│   │   ├── completeness.py
│   │   ├── uniqueness.py
│   │   ├── consistency.py
│   │   └── timeliness.py
│   ├── anomalies/         # Anomaly detection
│   │   ├── detector.py    # 15+ pattern detectors
│   │   └── rules.py       # Severity thresholds
│   ├── llm/               # Gemini integration
│   │   ├── rca.py         # Root cause analysis
│   │   └── remediator.py  # Remediation suggestions
│   ├── dashboard/         # Streamlit UI
│   │   └── app.py
│   └── deployment/        # AWS Lambda mock
│       ├── handler.py     # Lambda entry point
│       └── template.yaml  # SAM-like template
├── tests/                 # pytest tests
├── docker-compose.yml     # PostgreSQL + MySQL test DBs
├── requirements.txt
└── README.md
```

## Testing

```bash
pytest --cov=src tests/ -v
```

## License

MIT
