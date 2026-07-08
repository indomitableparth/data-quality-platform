-- ============================================================
-- MySQL init script: sample tables with injected anomalies
-- ============================================================

CREATE TABLE IF NOT EXISTS customers (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    first_name      VARCHAR(100) NOT NULL,
    last_name       VARCHAR(100) NOT NULL,
    email           VARCHAR(200),
    phone           VARCHAR(30),
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

INSERT INTO customers (first_name, last_name, email, phone, created_at, updated_at) VALUES
    ('Alice',   'Johnson',  'alice@example.com',  '+1-555-0101', '2025-01-15 10:00:00', '2025-06-01 12:00:00'),
    ('Bob',     'Smith',    'bob@example.com',    '+1-555-0102', '2025-01-20 11:00:00', '2025-06-02 13:00:00'),
    ('Charlie', 'Brown',    NULL,                 '+1-555-0103', '2025-02-01 09:00:00', '2025-05-20 14:00:00'),
    ('Diana',   'Prince',   'diana@example.com',  '+1-555-0104', '2025-02-10 08:00:00', '2025-06-03 15:00:00'),
    ('Eve',     'Davis',    NULL,                 '+1-555-0105', '2025-03-01 10:30:00', '2025-06-04 16:00:00'),
    ('Frank',   'Miller',   'frank@example.com',  NULL,          '2025-03-05 11:30:00', '2025-06-05 17:00:00'),
    ('Grace',   'Wilson',   NULL,                 '+1-555-0107', '2025-03-10 12:00:00', '2025-06-06 18:00:00'),
    ('Hank',    'Moore',    'hank@example.com',   '+1-555-0108', '2025-04-01 08:30:00', '2025-06-07 19:00:00'),
    ('Ivy',     'Taylor',   'ivy@example.com',    '+1-555-0109', '2025-04-05 09:30:00', '2025-06-08 20:00:00'),
    ('Jack',    'Anderson', NULL,                 '+1-555-0110', '2025-04-10 10:00:00', '2025-06-09 21:00:00'),
    ('Karen',   'Thomas',   'karen@example.com',  '+1-555-0111', '2025-04-15 11:00:00', '2025-06-10 22:00:00'),
    ('Leo',     'Jackson',  NULL,                 NULL,          '2025-05-01 12:00:00', '2025-06-11 23:00:00'),
    ('Mia',     'White',    'mia@example.com',    '+1-555-0113', '2025-05-05 08:00:00', '2025-06-12 08:00:00'),
    ('Nick',    'Harris',   'not-an-email',       '+1-555-0114', '2025-05-10 09:00:00', '2025-06-13 09:00:00'),
    ('Olivia',  'Martin',   NULL,                 '+1-555-0115', '2025-05-15 10:00:00', '2025-06-14 10:00:00'),
    ('Pete',    'Garcia',   'pete@example.com',   '+1-555-0116', '2025-05-20 11:00:00', '2025-06-15 11:00:00'),
    ('Quinn',   'Martinez', NULL,                 '+1-555-0117', '2025-06-01 12:00:00', '2025-06-16 12:00:00'),
    ('Rose',    'Robinson', 'rose@example.com',   '+1-555-0118', '2025-06-05 08:00:00', '2025-06-17 13:00:00'),
    ('Sam',     'Clark',    NULL,                 '+1-555-0119', '2025-06-10 09:00:00', '2025-06-18 14:00:00'),
    ('Tina',    'Lewis',    'tina@example.com',   '+1-555-0120', '2025-06-15 10:00:00', '2025-06-19 15:00:00'),
    ('Alice',   'Johnson',  'alice@example.com',  '+1-555-0101', '2025-06-20 10:00:00', '2025-06-20 10:00:00'),
    ('Bob',     'Smith',    'bob@example.com',    '+1-555-0102', '2025-06-20 10:01:00', '2025-06-20 10:01:00');

CREATE TABLE IF NOT EXISTS orders (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    order_id        VARCHAR(50) NOT NULL,
    customer_id     INT,
    product_name    VARCHAR(200),
    quantity        INT,
    unit_price      DECIMAL(10,2),
    total_amount    DECIMAL(12,2),
    order_date      TIMESTAMP NULL,
    ship_date       TIMESTAMP NULL,
    status          VARCHAR(30)
);

INSERT INTO orders (order_id, customer_id, product_name, quantity, unit_price, total_amount, order_date, ship_date, status) VALUES
    ('ORD-001', 1,    'Widget A',  2,  29.99,  59.98,  '2025-06-01 10:00:00', '2025-06-05 10:00:00', 'shipped'),
    ('ORD-002', 2,    'Widget B',  1,  49.99,  49.99,  '2025-06-02 11:00:00', '2025-06-06 11:00:00', 'shipped'),
    ('ORD-003', 3,    'Gadget C',  3,  19.99,  59.97,  '2025-06-03 12:00:00', '2025-06-07 12:00:00', 'delivered'),
    ('ORD-004', 4,    'Widget A',  1,  29.99,  29.99,  '2025-06-04 13:00:00', '2025-06-08 13:00:00', 'shipped'),
    ('ORD-005', 5,    'Gadget D',  5,   9.99,  49.95,  '2025-06-05 14:00:00', '2025-06-09 14:00:00', 'processing'),
    ('ORD-001', 1,    'Widget A',  2,  29.99,  59.98,  '2025-06-01 10:00:00', '2025-06-05 10:00:00', 'shipped'),
    ('ORD-003', 3,    'Gadget C',  3,  19.99,  59.97,  '2025-06-03 12:00:00', '2025-06-07 12:00:00', 'delivered'),
    ('ORD-006', 6,    'Widget E',  2,  39.99,  79.98,  '2025-06-10 10:00:00', '2027-12-31 10:00:00', 'processing'),
    ('ORD-007', 7,    'Gadget F',  1,  24.99,  24.99,  '2025-06-11 11:00:00', '2028-01-15 11:00:00', 'pending'),
    ('ORD-008', 8,    'Widget G',  1, -15.00, -15.00,  '2025-06-12 12:00:00', '2025-06-16 12:00:00', 'shipped'),
    ('ORD-009', 9,    'Gadget H',  2,  -5.50, -11.00,  '2025-06-13 13:00:00', '2025-06-17 13:00:00', 'shipped'),
    ('ORD-010', 9999, 'Widget I',  1,  15.00,  15.00,  '2025-06-14 14:00:00', '2025-06-18 14:00:00', 'shipped'),
    ('ORD-011', 8888, 'Gadget J',  3,  12.00,  36.00,  '2025-06-15 15:00:00', '2025-06-19 15:00:00', 'shipped'),
    ('ORD-012', NULL, 'Widget K',  1,  22.00,  22.00,  '2025-06-16 16:00:00', NULL,                   'pending'),
    ('ORD-013', 10,   'Widget A',  4,  29.99, 119.96,  '2025-06-17 10:00:00', '2025-06-21 10:00:00', 'delivered'),
    ('ORD-014', 11,   'Gadget C',  2,  19.99,  39.98,  '2025-06-18 11:00:00', '2025-06-22 11:00:00', 'shipped'),
    ('ORD-015', 12,   'Widget B',  1,  49.99,  49.99,  '2025-06-19 12:00:00', '2025-06-23 12:00:00', 'shipped'),
    ('ORD-016', 13,   'Gadget D',  3,   9.99,  29.97,  '2025-06-20 13:00:00', '2025-06-24 13:00:00', 'processing');

CREATE TABLE IF NOT EXISTS products (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    sku             VARCHAR(50) NOT NULL UNIQUE,
    name            VARCHAR(200) NOT NULL,
    category        VARCHAR(100),
    price           DECIMAL(10,2),
    inventory_count INT,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

INSERT INTO products (sku, name, category, price, inventory_count, created_at, updated_at) VALUES
    ('SKU-001', 'Widget A',        'Widgets', 29.99,  150, '2025-01-01 10:00:00', '2025-06-01 10:00:00'),
    ('SKU-002', 'Widget B',        'Widgets', 49.99,   80, '2025-01-02 10:00:00', '2025-06-02 10:00:00'),
    ('SKU-003', 'Gadget C',        'Gadgets', 19.99,  200, '2025-01-03 10:00:00', '2025-06-03 10:00:00'),
    ('SKU-004', 'Gadget D',        'Gadgets',  9.99,  500, '2025-01-04 10:00:00', '2025-06-04 10:00:00'),
    ('SKU-005', 'Widget E',        'Widgets', 39.99,   60, '2025-02-01 10:00:00', '2025-06-05 10:00:00'),
    ('SKU-006', 'Gadget F',        'Gadgets', 24.99,  120, '2025-02-15 10:00:00', '2025-06-06 10:00:00'),
    ('SKU-007', 'Widget G',        'Widgets',-15.00,   30, '2025-03-01 10:00:00', '2025-06-07 10:00:00'),
    ('SKU-008', 'Gadget H',        'Gadgets', -5.50,   45, '2025-03-15 10:00:00', '2025-06-08 10:00:00'),
    ('SKU-009', 'Widget I',        'Widgets', 15.00,   90, '2025-04-01 10:00:00', '2025-06-09 10:00:00'),
    ('SKU-010', 'Gadget J',        'Gadgets', 12.00,   75, '2025-04-15 10:00:00', '2025-06-10 10:00:00'),
    ('SKU-011', 'Orphan Widget X', 'Widgets', 99.99,    0, '2025-05-01 10:00:00', '2025-05-01 10:00:00'),
    ('SKU-012', 'Orphan Gadget Y', 'Gadgets', 88.88,    0, '2025-05-15 10:00:00', '2025-05-15 10:00:00'),
    ('SKU-013', 'Bad Stock Z',     'Widgets', 10.00,   -5, '2025-06-01 10:00:00', '2025-06-01 10:00:00');
