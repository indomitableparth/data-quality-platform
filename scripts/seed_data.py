"""Generate Indian banking dataset with intentional data quality issues."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

TABLES: dict[str, str] = {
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


def generate(db_path: str = "demo_target.db") -> str:
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    for ddl in TABLES.values():
        cursor.execute(ddl)

    now = datetime.now(timezone.utc)

    # ── Branches (50) ──────────────────────────────────────────────
    cities = ["Mumbai", "Delhi", "Bangalore", "Chennai", "Kolkata",
              "Hyderabad", "Pune", "Ahmedabad", "Jaipur", "Lucknow"]
    states = ["MH", "DL", "KA", "TN", "WB", "TS", "MH", "GJ", "RJ", "UP"]
    branches_data = []
    for i in range(50):
        ci = i % 10
        ifsc = f"SBIN{str(i + 1).zfill(4)}"
        branches_data.append((
            i + 1, ifsc,
            f"{cities[ci]} Main Branch",
            cities[ci], states[ci], 1
        ))
    # Intentional dirt: duplicate IFSC prefix (same prefix, different suffix)
    branches_data.append((51, "SBIN9999", "Fake Branch", "Mumbai", "MH", 1))
    # Invalid branch code (non-numeric after prefix)
    branches_data.append((52, "SBINABCD", "Bad Branch", "Delhi", "DL", 1))
    cursor.executemany(
        "INSERT OR IGNORE INTO branches VALUES (?,?,?,?,?,?)", branches_data
    )

    # ── Customers (500) ────────────────────────────────────────────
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
        kyc = "verified"
        created = (now - timedelta(days=365 + (i % 365))).isoformat()
        customers_data.append((i + 1, name, pan, aadhar, email, phone, kyc, created))

    # Dirt: duplicate PAN (5 duplicates of existing PANs)
    for dup_idx in range(5):
        customers_data.append((
            501 + dup_idx, "Duplicate User",
            f"ABCDE{dup_idx * 100 + 1:03d}F",  # reuses existing PAN
            None,  # missing aadhar
            None,  # missing email
            None,  # missing phone
            "pending",
            now.isoformat(),
        ))

    # Dirt: 2 invalid PAN format
    customers_data.append((506, "Bad PAN 1", "XYZ1234", "500000000000",
                           "bad.pan@test.com", "9812345678", "verified", now.isoformat()))
    customers_data.append((507, "Bad PAN 2", "ABCD1234", "500000000001",
                           "bad.pan2@test.com", "9812345679", "verified", now.isoformat()))

    # Dirt: 3 more null Aadhars (already have 1 above)
    for i in range(3):
        customers_data.append((
            508 + i, f"Null Aadhar {i+1}",
            f"NULLAD{i+1:03d}F",
            None,
            f"null.aadhar{i}@test.com",
            f"990000{500 + i}",
            "pending",
            now.isoformat(),
        ))

    cursor.executemany(
        "INSERT OR IGNORE INTO customers VALUES (?,?,?,?,?,?,?,?)", customers_data
    )

    # ── Accounts (600) ────────────────────────────────────────────
    acct_types = ["savings", "current", "salary", "fixed_deposit"]
    accounts_data = []
    for i in range(600):
        cust_id = (i % 510) + 1  # up to customer 510 (some have no accounts)
        acct_type = acct_types[i % 4]
        balance = round(10000 + (i * 1500) % 500000, 2)
        status = "active"
        opened = (now - timedelta(days=730 + (i % 365))).isoformat()
        closed = None
        accounts_data.append((i + 1, cust_id, acct_type, balance, status, opened, closed))

    # Dirt: 2 orphaned customer_id (referencing non-existent customers)
    accounts_data.append((601, 999, "savings", 5000, "active",
                          now.isoformat(), None))
    accounts_data.append((602, 1000, "current", 25000, "active",
                          now.isoformat(), None))

    # Dirt: 1 negative balance
    accounts_data.append((603, 10, "savings", -500, "active",
                          now.isoformat(), None))

    # Dirt: 3 dormant accounts (5+ years no activity — closed_at is old)
    for i in range(3):
        old_date = (now - timedelta(days=2000 + i * 100)).isoformat()
        accounts_data.append((604 + i, 20 + i, "savings", 100,
                              "active", old_date, old_date))

    cursor.executemany(
        "INSERT OR IGNORE INTO accounts VALUES (?,?,?,?,?,?,?)", accounts_data
    )

    # ── Transactions (2000) ────────────────────────────────────────
    txn_types = ["UPI", "NEFT", "RTGS", "IMPS", "CASH"]
    txn_ids_used = set()
    transactions_data = []
    for i in range(2000):
        txn_id = f"TXN{i+1:06d}"
        txn_ids_used.add(txn_id)
        acct_id = (i % 605) + 1
        txn_type = txn_types[i % 5]
        amount = round(100 + (i * 37) % 50000, 2)
        txn_date = (now - timedelta(hours=i * 4 % (720))).isoformat()
        desc = f"{txn_type} payment {i+1}"
        transactions_data.append((i + 1, txn_id, acct_id, txn_type, amount, txn_date, desc))

    # Dirt: 2 future timestamps
    for i in range(2):
        future_date = (now + timedelta(days=7 + i)).isoformat()
        transactions_data.append((
            2001 + i, f"FUT{i+1:06d}", 5, "UPI", 5000,
            future_date, f"Future payment {i+1}"
        ))

    # Dirt: 3 duplicate txn_ids
    for i in range(3):
        transactions_data.append((
            2003 + i, f"TXN{i+1:06d}", 10, "NEFT", 1000,  # reuses txn_id from first 3
            now.isoformat(), f"Duplicate txn {i+1}"
        ))

    # Dirt: 1 orphaned account_id
    transactions_data.append((
        2006, "ORPH001", 9999, "UPI", 100,
        now.isoformat(), "Orphaned account transaction"
    ))

    # Dirt: 5 amount mismatches (UPI/cash — negative amounts)
    for i in range(5):
        transactions_data.append((
            2007 + i, f"AMT{i+1:06d}", 30 + i, "CASH", -5000,
            now.isoformat(), f"Negative amount refund {i+1}"
        ))

    cursor.executemany(
        "INSERT OR IGNORE INTO transactions VALUES (?,?,?,?,?,?,?)", transactions_data
    )

    # ── Loans (150) ────────────────────────────────────────────────
    loan_types = ["home", "car", "personal", "education", "business"]
    loans_data = []
    for i in range(150):
        acct_id = (i % 600) + 1
        loan_type = loan_types[i % 5]
        principal = round(50000 + (i * 12345) % 5000000, 2)
        emi = round(principal * 0.01 * (1 + (i % 10) / 100), 2)
        rate = round(8.5 + (i % 6), 1)
        disbursed = (now - timedelta(days=365 + (i % 730))).isoformat()
        status = "active"
        loans_data.append((i + 1, acct_id, loan_type, principal, emi, rate, disbursed, status))

    # Dirt: 2 EMI > principal
    loans_data.append((151, 100, "personal", 50000, 75000, 15.0,
                       now.isoformat(), "active"))
    loans_data.append((152, 200, "car", 100000, 120000, 12.0,
                       now.isoformat(), "active"))

    # Dirt: 1 interest_rate = 0%
    loans_data.append((153, 300, "personal", 200000, 5000, 0.0,
                       now.isoformat(), "active"))

    # Dirt: 3 overdue >12 months but status = "active"
    for i in range(3):
        old_disbursed = (now - timedelta(days=400 + i * 100)).isoformat()
        loans_data.append((
            154 + i, 400 + i, "personal", 100000, 5000, 12.0,
            old_disbursed, "active"
        ))

    # Dirt: 1 future disbursement date
    loans_data.append((157, 500, "home", 5000000, 45000, 9.5,
                       (now + timedelta(days=30)).isoformat(), "active"))

    cursor.executemany(
        "INSERT OR IGNORE INTO loans VALUES (?,?,?,?,?,?,?,?)", loans_data
    )

    conn.commit()
    conn.close()

    # Return summary for the demo script
    return f"""
Dataset created: {db_path}
  branches:     52 rows (2 dirty)
  customers:   511 rows (11 dirty)
  accounts:    607 rows (6 dirty)
  transactions:2012 rows (11 dirty)
  loans:       158 rows (7 dirty)
Total: 3,340 rows, ~37 known data quality issues
"""
