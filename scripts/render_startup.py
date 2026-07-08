from __future__ import annotations

import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("render_startup")

BANKING_TABLES: dict[str, str] = {
    "branches": """
        CREATE TABLE IF NOT EXISTS branches (
            id INTEGER PRIMARY KEY,
            ifsc TEXT NOT NULL UNIQUE,
            branch_name TEXT NOT NULL,
            city TEXT NOT NULL,
            state TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1
        )
    """,
    "customers": """
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            pan TEXT,
            aadhar TEXT,
            email TEXT,
            phone TEXT,
            kyc_status TEXT DEFAULT 'verified',
            created_at TEXT NOT NULL
        )
    """,
    "accounts": """
        CREATE TABLE IF NOT EXISTS accounts (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            account_type TEXT NOT NULL,
            balance REAL DEFAULT 0.0,
            status TEXT DEFAULT 'active',
            opened_at TEXT NOT NULL,
            closed_at TEXT,
            FOREIGN KEY (customer_id) REFERENCES customers(id)
        )
    """,
    "transactions": """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY,
            txn_id TEXT NOT NULL UNIQUE,
            account_id INTEGER NOT NULL,
            txn_type TEXT NOT NULL,
            amount REAL NOT NULL,
            txn_date TEXT NOT NULL,
            description TEXT,
            FOREIGN KEY (account_id) REFERENCES accounts(id)
        )
    """,
    "loans": """
        CREATE TABLE IF NOT EXISTS loans (
            id INTEGER PRIMARY KEY,
            account_id INTEGER NOT NULL,
            loan_type TEXT NOT NULL,
            principal REAL NOT NULL,
            emi REAL NOT NULL,
            interest_rate REAL NOT NULL,
            disbursed_at TEXT NOT NULL,
            status TEXT DEFAULT 'active',
            FOREIGN KEY (account_id) REFERENCES accounts(id)
        )
    """,
}

METADATA_DDL = """
    CREATE TABLE IF NOT EXISTS dq_profile_runs (
        id SERIAL PRIMARY KEY,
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
        id SERIAL PRIMARY KEY,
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
"""


def seed_banking_data(db_url: str) -> None:
    from sqlalchemy import create_engine, text

    engine = create_engine(db_url)
    with engine.connect() as conn:
        for ddl in BANKING_TABLES.values():
            conn.execute(text(ddl))

        existing = conn.execute(text("SELECT COUNT(*) FROM branches")).scalar()
        if existing and existing > 0:
            logger.info("Banking data already seeded (%d branches), skipping", existing)
            return

        now = datetime.now(timezone.utc)

        cities = ["Mumbai", "Delhi", "Bangalore", "Chennai", "Kolkata",
                  "Hyderabad", "Pune", "Ahmedabad", "Jaipur", "Lucknow"]
        states = ["MH", "DL", "KA", "TN", "WB", "TS", "MH", "GJ", "RJ", "UP"]
        branches_data = []
        for i in range(50):
            ci = i % 10
            ifsc = f"SBIN{str(i + 1).zfill(4)}"
            branches_data.append({"id": i+1, "ifsc": ifsc, "name": f"{cities[ci]} Main Branch",
                                  "city": cities[ci], "state": states[ci], "active": 1})
        branches_data.append({"id": 51, "ifsc": "SBIN9999", "name": "Fake Branch", "city": "Mumbai", "state": "MH", "active": 1})
        branches_data.append({"id": 52, "ifsc": "SBINABCD", "name": "Bad Branch", "city": "Delhi", "state": "DL", "active": 1})
        for b in branches_data:
            conn.execute(text("INSERT INTO branches (id, ifsc, branch_name, city, state, active) VALUES (:id, :ifsc, :name, :city, :state, :active) ON CONFLICT DO NOTHING"), b)

        first_names = ["Amit", "Priya", "Rahul", "Sunita", "Vikram", "Anjali",
                       "Rajesh", "Neha", "Sandeep", "Pooja", "Manish", "Kavita"]
        last_names = ["Sharma", "Patel", "Verma", "Singh", "Kumar", "Reddy",
                      "Joshi", "Gupta", "Nair", "Das", "Iyer", "Mehta"]
        customers_data = []
        for i in range(500):
            name = f"{first_names[i % 12]} {last_names[i % 12]}"
            pan = f"ABCDE{i + 1:03d}F"
            aadhar = f"{400000000000 + i}"
            email = f"{first_names[i % 12].lower()}.{last_names[i % 12].lower()}{i}@example.com"
            phone = f"98{70000000 + i:08d}"
            created = (now - timedelta(days=365 + (i % 365))).isoformat()
            customers_data.append({"id": i+1, "name": name, "pan": pan, "aadhar": aadhar, "email": email, "phone": phone, "kyc": "verified", "created": created})

        for dup_idx in range(5):
            customers_data.append({"id": 501+dup_idx, "name": "Duplicate User",
                                   "pan": f"ABCDE{dup_idx*100+1:03d}F", "aadhar": None,
                                   "email": None, "phone": None, "kyc": "pending",
                                   "created": now.isoformat()})

        customers_data.append({"id": 506, "name": "Bad PAN 1", "pan": "XYZ1234", "aadhar": "500000000000",
                               "email": "bad.pan@test.com", "phone": "9812345678", "kyc": "verified",
                               "created": now.isoformat()})
        customers_data.append({"id": 507, "name": "Bad PAN 2", "pan": "ABCD1234", "aadhar": "500000000001",
                               "email": "bad.pan2@test.com", "phone": "9812345679", "kyc": "verified",
                               "created": now.isoformat()})
        for i in range(3):
            customers_data.append({"id": 508+i, "name": f"Null Aadhar {i+1}",
                                   "pan": f"NULLAD{i+1:03d}F", "aadhar": None,
                                   "email": f"null.aadhar{i}@test.com", "phone": f"990000{500+i}",
                                   "kyc": "pending", "created": now.isoformat()})

        for c in customers_data:
            conn.execute(text("INSERT INTO customers (id, name, pan, aadhar, email, phone, kyc_status, created_at) VALUES (:id, :name, :pan, :aadhar, :email, :phone, :kyc, :created) ON CONFLICT DO NOTHING"), c)

        acct_types = ["savings", "current", "salary", "fixed_deposit"]
        accounts_data = []
        for i in range(600):
            cust_id = (i % 510) + 1
            acct_type = acct_types[i % 4]
            balance = round(10000 + (i * 1500) % 500000, 2)
            opened = (now - timedelta(days=730 + (i % 365))).isoformat()
            accounts_data.append({"id": i+1, "customer_id": cust_id, "type": acct_type,
                                  "balance": balance, "status": "active", "opened": opened, "closed": None})

        accounts_data.append({"id": 601, "customer_id": 999, "type": "savings", "balance": 5000,
                              "status": "active", "opened": now.isoformat(), "closed": None})
        accounts_data.append({"id": 602, "customer_id": 1000, "type": "current", "balance": 25000,
                              "status": "active", "opened": now.isoformat(), "closed": None})
        accounts_data.append({"id": 603, "customer_id": 10, "type": "savings", "balance": -500,
                              "status": "active", "opened": now.isoformat(), "closed": None})
        for i in range(3):
            old_date = (now - timedelta(days=2000 + i * 100)).isoformat()
            accounts_data.append({"id": 604+i, "customer_id": 20+i, "type": "savings", "balance": 100,
                                  "status": "active", "opened": old_date, "closed": old_date})

        for a in accounts_data:
            conn.execute(text("INSERT INTO accounts (id, customer_id, account_type, balance, status, opened_at, closed_at) VALUES (:id, :customer_id, :type, :balance, :status, :opened, :closed) ON CONFLICT DO NOTHING"), a)

        txn_types = ["UPI", "NEFT", "RTGS", "IMPS", "CASH"]
        transactions_data = []
        for i in range(2000):
            txn_id = f"TXN{i+1:06d}"
            acct_id = (i % 605) + 1
            txn_type = txn_types[i % 5]
            amount = round(100 + (i * 37) % 50000, 2)
            txn_date = (now - timedelta(hours=i * 4 % (720))).isoformat()
            desc = f"{txn_type} payment {i+1}"
            transactions_data.append({"id": i+1, "txn_id": txn_id, "account_id": acct_id,
                                      "type": txn_type, "amount": amount, "date": txn_date, "desc": desc})

        for i in range(2):
            future_date = (now + timedelta(days=7 + i)).isoformat()
            transactions_data.append({"id": 2001+i, "txn_id": f"FUT{i+1:06d}", "account_id": 5,
                                      "type": "UPI", "amount": 5000, "date": future_date,
                                      "desc": f"Future payment {i+1}"})

        for i in range(3):
            transactions_data.append({"id": 2003+i, "txn_id": f"TXN{i+1:06d}", "account_id": 10,
                                      "type": "NEFT", "amount": 1000, "date": now.isoformat(),
                                      "desc": f"Duplicate txn {i+1}"})

        transactions_data.append({"id": 2006, "txn_id": "ORPH001", "account_id": 9999,
                                  "type": "UPI", "amount": 100, "date": now.isoformat(),
                                  "desc": "Orphaned account transaction"})

        for i in range(5):
            transactions_data.append({"id": 2007+i, "txn_id": f"AMT{i+1:06d}", "account_id": 30+i,
                                      "type": "CASH", "amount": -5000, "date": now.isoformat(),
                                      "desc": f"Negative amount refund {i+1}"})

        for t in transactions_data:
            conn.execute(text("INSERT INTO transactions (id, txn_id, account_id, txn_type, amount, txn_date, description) VALUES (:id, :txn_id, :account_id, :type, :amount, :date, :desc) ON CONFLICT DO NOTHING"), t)

        loan_types = ["home", "car", "personal", "education", "business"]
        loans_data = []
        for i in range(150):
            acct_id = (i % 600) + 1
            loan_type = loan_types[i % 5]
            principal = round(50000 + (i * 12345) % 5000000, 2)
            emi = round(principal * 0.01 * (1 + (i % 10) / 100), 2)
            rate = round(8.5 + (i % 6), 1)
            disbursed = (now - timedelta(days=365 + (i % 730))).isoformat()
            loans_data.append({"id": i+1, "account_id": acct_id, "type": loan_type,
                               "principal": principal, "emi": emi, "rate": rate,
                               "disbursed": disbursed, "status": "active"})

        loans_data.append({"id": 151, "account_id": 100, "type": "personal", "principal": 50000,
                           "emi": 75000, "rate": 15.0, "disbursed": now.isoformat(), "status": "active"})
        loans_data.append({"id": 152, "account_id": 200, "type": "car", "principal": 100000,
                           "emi": 120000, "rate": 12.0, "disbursed": now.isoformat(), "status": "active"})
        loans_data.append({"id": 153, "account_id": 300, "type": "personal", "principal": 200000,
                           "emi": 5000, "rate": 0.0, "disbursed": now.isoformat(), "status": "active"})
        for i in range(3):
            old_disbursed = (now - timedelta(days=400 + i * 100)).isoformat()
            loans_data.append({"id": 154+i, "account_id": 400+i, "type": "personal", "principal": 100000,
                               "emi": 5000, "rate": 12.0, "disbursed": old_disbursed, "status": "active"})
        loans_data.append({"id": 157, "account_id": 500, "type": "home", "principal": 5000000,
                           "emi": 45000, "rate": 9.5,
                           "disbursed": (now + timedelta(days=30)).isoformat(), "status": "active"})

        for l in loans_data:
            conn.execute(text("INSERT INTO loans (id, account_id, loan_type, principal, emi, interest_rate, disbursed_at, status) VALUES (:id, :account_id, :type, :principal, :emi, :rate, :disbursed, :status) ON CONFLICT DO NOTHING"), l)

        conn.commit()

    engine.dispose()
    logger.info("Banking data seeded successfully")


def setup_metadata_tables(db_url: str) -> None:
    from sqlalchemy import create_engine, text

    engine = create_engine(db_url)
    with engine.connect() as conn:
        for statement in METADATA_DDL.strip().split(";"):
            stmt = statement.strip()
            if stmt:
                conn.execute(text(stmt + ";"))
        conn.commit()
    engine.dispose()
    logger.info("Metadata tables created")


def is_pipeline_complete(db_url: str) -> bool:
    from sqlalchemy import create_engine, text

    try:
        engine = create_engine(db_url)
        with engine.connect() as conn:
            count = conn.execute(text("SELECT COUNT(*) FROM dq_profile_runs")).scalar() or 0
        engine.dispose()
        return count > 0
    except Exception:
        return False


def run_pipeline(db_url: str, metadata_db_url: str) -> None:
    logger.info("Running profiling pipeline...")

    from src.profiler.engine import run_profiling
    from src.anomalies.detector import detect_anomalies

    result = run_profiling(
        db_url=db_url,
        metadata_db_url=metadata_db_url,
    )
    logger.info("Profiled %d tables, %d reports", result["tables_profiled"], result["total_reports"])

    anomalies = detect_anomalies(
        profiling_result=result,
        db_url=db_url,
        metadata_db_url=metadata_db_url,
    )
    logger.info("Detected %d anomalies", len(anomalies))

    api_key = os.getenv("OPENROUTER_API_KEY", "")
    if api_key and anomalies:
        try:
            from src.llm.remediator import enrich_anomalies_with_rca
            anomalies = enrich_anomalies_with_rca(
                anomalies=anomalies,
                metadata_db_url=metadata_db_url,
            )
            logger.info("RCA complete for %d anomalies", len(anomalies))
        except Exception:
            logger.exception("RCA failed, continuing without it")


def main() -> None:
    logger.info("=" * 60)
    logger.info("DATAGUARD DEPLOY - Render Startup")
    logger.info("=" * 60)

    db_url = os.getenv("TARGET_DB_URL", "")
    metadata_db_url = os.getenv("METADATA_DB_URL", db_url)

    if not db_url:
        logger.error("TARGET_DB_URL environment variable not set")
        sys.exit(1)

    logger.info("Database URL: %s", db_url.replace(db_url.split("@")[-1] if "@" in db_url else "", "***hidden***"))

    logger.info("Step 1/4: Setting up metadata tables...")
    setup_metadata_tables(metadata_db_url)

    logger.info("Step 2/4: Seeding banking data...")
    seed_banking_data(db_url)

    if not is_pipeline_complete(metadata_db_url):
        logger.info("Step 3/4: Running profiling & anomaly detection pipeline...")
        run_pipeline(db_url, metadata_db_url)
    else:
        logger.info("Step 3/4: Pipeline already completed, skipping")

    logger.info("Step 4/4: Starting dashboard server...")
    os.environ["METADATA_DB_URL"] = metadata_db_url

    import uvicorn

    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    logger.info("Dashboard starting at http://%s:%s", host, port)

    uvicorn.run(
        "src.dashboard.app:app",
        host=host,
        port=port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
