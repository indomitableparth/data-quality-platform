-- ============================================================
-- PostgreSQL init script: sample tables with injected anomalies
-- ============================================================

-- Create metadata tables for storing profiling results
CREATE TABLE IF NOT EXISTS dq_profile_runs (
    id              SERIAL PRIMARY KEY,
    run_id          UUID NOT NULL,
    run_at          TIMESTAMP NOT NULL DEFAULT NOW(),
    db_type         VARCHAR(20) NOT NULL,
    db_name         VARCHAR(100) NOT NULL,
    table_name      VARCHAR(100) NOT NULL,
    column_name     VARCHAR(100),
    dimension       VARCHAR(50) NOT NULL,
    metric_name     VARCHAR(100) NOT NULL,
    metric_value    DOUBLE PRECISION,
    score           DOUBLE PRECISION,
    issues          JSONB DEFAULT '[]'::jsonb
);

CREATE TABLE IF NOT EXISTS dq_anomalies (
    id                  SERIAL PRIMARY KEY,
    run_id              UUID NOT NULL,
    detected_at         TIMESTAMP NOT NULL DEFAULT NOW(),
    db_name             VARCHAR(100) NOT NULL,
    table_name          VARCHAR(100) NOT NULL,
    column_name         VARCHAR(100),
    anomaly_type        VARCHAR(100) NOT NULL,
    severity            VARCHAR(20) NOT NULL,
    description         TEXT,
    metric_value        DOUBLE PRECISION,
    historical_average  DOUBLE PRECISION,
    sql_check_query     TEXT,
    rca_root_cause      TEXT,
    rca_confidence      DOUBLE PRECISION,
    rca_remediation     TEXT,
    rca_sql_fix         TEXT
);

CREATE INDEX IF NOT EXISTS idx_profile_runs_run_id ON dq_profile_runs(run_id);
CREATE INDEX IF NOT EXISTS idx_profile_runs_table ON dq_profile_runs(table_name, dimension);
CREATE INDEX IF NOT EXISTS idx_anomalies_run_id ON dq_anomalies(run_id);
CREATE INDEX IF NOT EXISTS idx_anomalies_table ON dq_anomalies(table_name);

-- ============================================================
-- Sample data tables with injected anomalies
-- ============================================================

-- Customers table: ~15% NULL emails, some duplicates
CREATE TABLE IF NOT EXISTS customers (
    id              SERIAL PRIMARY KEY,
    first_name      VARCHAR(100) NOT NULL,
    last_name       VARCHAR(100) NOT NULL,
    email           VARCHAR(200),
    phone           VARCHAR(30),
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW()
);

INSERT INTO customers (first_name, last_name, email, phone, created_at, updated_at) VALUES
    ('Alice',   'Johnson',  'alice@example.com',    '+1-555-0101', '2025-01-15 10:00:00', '2025-06-01 12:00:00'),
    ('Bob',     'Smith',    'bob@example.com',      '+1-555-0102', '2025-01-20 11:00:00', '2025-06-02 13:00:00'),
    ('Charlie', 'Brown',    NULL,                   '+1-555-0103', '2025-02-01 09:00:00', '2025-05-20 14:00:00'),
    ('Diana',   'Prince',   'diana@example.com',    '+1-555-0104', '2025-02-10 08:00:00', '2025-06-03 15:00:00'),
    ('Eve',     'Davis',    NULL,                   '+1-555-0105', '2025-03-01 10:30:00', '2025-06-04 16:00:00'),
    ('Frank',   'Miller',   'frank@example.com',    NULL,          '2025-03-05 11:30:00', '2025-06-05 17:00:00'),
    ('Grace',   'Wilson',   NULL,                   '+1-555-0107', '2025-03-10 12:00:00', '2025-06-06 18:00:00'),
    ('Hank',    'Moore',    'hank@example.com',     '+1-555-0108', '2025-04-01 08:30:00', '2025-06-07 19:00:00'),
    ('Ivy',     'Taylor',   'ivy@example.com',      '+1-555-0109', '2025-04-05 09:30:00', '2025-06-08 20:00:00'),
    ('Jack',    'Anderson', NULL,                   '+1-555-0110', '2025-04-10 10:00:00', '2025-06-09 21:00:00'),
    ('Karen',   'Thomas',   'karen@example.com',    '+1-555-0111', '2025-04-15 11:00:00', '2025-06-10 22:00:00'),
    ('Leo',     'Jackson',  NULL,                   NULL,          '2025-05-01 12:00:00', '2025-06-11 23:00:00'),
    ('Mia',     'White',    'mia@example.com',      '+1-555-0113', '2025-05-05 08:00:00', '2025-06-12 08:00:00'),
    ('Nick',    'Harris',   'not-an-email',         '+1-555-0114', '2025-05-10 09:00:00', '2025-06-13 09:00:00'),
    ('Olivia',  'Martin',   NULL,                   '+1-555-0115', '2025-05-15 10:00:00', '2025-06-14 10:00:00'),
    ('Pete',    'Garcia',   'pete@example.com',     '+1-555-0116', '2025-05-20 11:00:00', '2025-06-15 11:00:00'),
    ('Quinn',   'Martinez', NULL,                   '+1-555-0117', '2025-06-01 12:00:00', '2025-06-16 12:00:00'),
    ('Rose',    'Robinson', 'rose@example.com',     '+1-555-0118', '2025-06-05 08:00:00', '2025-06-17 13:00:00'),
    ('Sam',     'Clark',    NULL,                   '+1-555-0119', '2025-06-10 09:00:00', '2025-06-18 14:00:00'),
    ('Tina',    'Lewis',    'tina@example.com',     '+1-555-0120', '2025-06-15 10:00:00', '2025-06-19 15:00:00'),
    -- Duplicates (same name/email as existing)
    ('Alice',   'Johnson',  'alice@example.com',    '+1-555-0101', '2025-06-20 10:00:00', '2025-06-20 10:00:00'),
    ('Bob',     'Smith',    'bob@example.com',      '+1-555-0102', '2025-06-20 10:01:00', '2025-06-20 10:01:00');

-- Orders table: duplicate order_ids, future ship_dates, FK violations, negative prices
CREATE TABLE IF NOT EXISTS orders (
    id              SERIAL PRIMARY KEY,
    order_id        VARCHAR(50) NOT NULL,
    customer_id     INTEGER,
    product_name    VARCHAR(200),
    quantity        INTEGER,
    unit_price      NUMERIC(10,2),
    total_amount    NUMERIC(12,2),
    order_date      TIMESTAMP,
    ship_date       TIMESTAMP,
    status          VARCHAR(30)
);

INSERT INTO orders (order_id, customer_id, product_name, quantity, unit_price, total_amount, order_date, ship_date, status) VALUES
    ('ORD-001', 1,    'Widget A',       2,    29.99,   59.98,  '2025-06-01 10:00:00', '2025-06-05 10:00:00', 'shipped'),
    ('ORD-002', 2,    'Widget B',       1,    49.99,   49.99,  '2025-06-02 11:00:00', '2025-06-06 11:00:00', 'shipped'),
    ('ORD-003', 3,    'Gadget C',       3,    19.99,   59.97,  '2025-06-03 12:00:00', '2025-06-07 12:00:00', 'delivered'),
    ('ORD-004', 4,    'Widget A',       1,    29.99,   29.99,  '2025-06-04 13:00:00', '2025-06-08 13:00:00', 'shipped'),
    ('ORD-005', 5,    'Gadget D',       5,    9.99,    49.95,  '2025-06-05 14:00:00', '2025-06-09 14:00:00', 'processing'),
    -- Duplicate order_ids
    ('ORD-001', 1,    'Widget A',       2,    29.99,   59.98,  '2025-06-01 10:00:00', '2025-06-05 10:00:00', 'shipped'),
    ('ORD-003', 3,    'Gadget C',       3,    19.99,   59.97,  '2025-06-03 12:00:00', '2025-06-07 12:00:00', 'delivered'),
    -- Future ship dates (anomaly)
    ('ORD-006', 6,    'Widget E',       2,    39.99,   79.98,  '2025-06-10 10:00:00', '2027-12-31 10:00:00', 'processing'),
    ('ORD-007', 7,    'Gadget F',       1,    24.99,   24.99,  '2025-06-11 11:00:00', '2028-01-15 11:00:00', 'pending'),
    -- Negative prices (anomaly)
    ('ORD-008', 8,    'Widget G',       1,   -15.00,  -15.00,  '2025-06-12 12:00:00', '2025-06-16 12:00:00', 'shipped'),
    ('ORD-009', 9,    'Gadget H',       2,   -5.50,   -11.00,  '2025-06-13 13:00:00', '2025-06-17 13:00:00', 'shipped'),
    -- FK violations: customer_id references non-existent customers
    ('ORD-010', 9999, 'Widget I',       1,    15.00,   15.00,  '2025-06-14 14:00:00', '2025-06-18 14:00:00', 'shipped'),
    ('ORD-011', 8888, 'Gadget J',       3,    12.00,   36.00,  '2025-06-15 15:00:00', '2025-06-19 15:00:00', 'shipped'),
    ('ORD-012', NULL, 'Widget K',       1,    22.00,   22.00,  '2025-06-16 16:00:00', NULL,                   'pending'),
    -- Normal orders
    ('ORD-013', 10,   'Widget A',       4,    29.99,  119.96,  '2025-06-17 10:00:00', '2025-06-21 10:00:00', 'delivered'),
    ('ORD-014', 11,   'Gadget C',       2,    19.99,   39.98,  '2025-06-18 11:00:00', '2025-06-22 11:00:00', 'shipped'),
    ('ORD-015', 12,   'Widget B',       1,    49.99,   49.99,  '2025-06-19 12:00:00', '2025-06-23 12:00:00', 'shipped'),
    ('ORD-016', 13,   'Gadget D',       3,     9.99,   29.97,  '2025-06-20 13:00:00', '2025-06-24 13:00:00', 'processing');

-- Products table: negative prices, orphaned products (no orders reference them)
CREATE TABLE IF NOT EXISTS products (
    id              SERIAL PRIMARY KEY,
    sku             VARCHAR(50) NOT NULL UNIQUE,
    name            VARCHAR(200) NOT NULL,
    category        VARCHAR(100),
    price           NUMERIC(10,2),
    inventory_count INTEGER,
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW()
);

INSERT INTO products (sku, name, category, price, inventory_count, created_at, updated_at) VALUES
    ('SKU-001', 'Widget A',   'Widgets',  29.99,  150, '2025-01-01 10:00:00', '2025-06-01 10:00:00'),
    ('SKU-002', 'Widget B',   'Widgets',  49.99,  80,  '2025-01-02 10:00:00', '2025-06-02 10:00:00'),
    ('SKU-003', 'Gadget C',   'Gadgets',  19.99,  200, '2025-01-03 10:00:00', '2025-06-03 10:00:00'),
    ('SKU-004', 'Gadget D',   'Gadgets',  9.99,   500, '2025-01-04 10:00:00', '2025-06-04 10:00:00'),
    ('SKU-005', 'Widget E',   'Widgets',  39.99,  60,  '2025-02-01 10:00:00', '2025-06-05 10:00:00'),
    ('SKU-006', 'Gadget F',   'Gadgets',  24.99,  120, '2025-02-15 10:00:00', '2025-06-06 10:00:00'),
    ('SKU-007', 'Widget G',   'Widgets', -15.00,  30,  '2025-03-01 10:00:00', '2025-06-07 10:00:00'),
    ('SKU-008', 'Gadget H',   'Gadgets',  -5.50,  45,  '2025-03-15 10:00:00', '2025-06-08 10:00:00'),
    ('SKU-009', 'Widget I',   'Widgets',  15.00,  90,  '2025-04-01 10:00:00', '2025-06-09 10:00:00'),
    ('SKU-010', 'Gadget J',   'Gadgets',  12.00,  75,  '2025-04-15 10:00:00', '2025-06-10 10:00:00'),
    -- Orphaned products (never ordered)
    ('SKU-011', 'Orphan Widget X', 'Widgets', 99.99,  0,  '2025-05-01 10:00:00', '2025-05-01 10:00:00'),
    ('SKU-012', 'Orphan Gadget Y', 'Gadgets', 88.88,  0,  '2025-05-15 10:00:00', '2025-05-15 10:00:00'),
    -- Negative inventory
    ('SKU-013', 'Bad Stock Z',     'Widgets', 10.00, -5,  '2025-06-01 10:00:00', '2025-06-01 10:00:00');
