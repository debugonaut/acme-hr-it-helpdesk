-- Acme Corp HR/IT helpdesk database: schema and seed data.
-- Runs automatically in the Postgres container on first start.

CREATE TABLE IF NOT EXISTS employees (
    employee_code   TEXT PRIMARY KEY,
    full_name       TEXT NOT NULL,
    department      TEXT NOT NULL,
    job_title       TEXT NOT NULL,
    manager_code    TEXT,
    work_email      TEXT NOT NULL,
    personal_email  TEXT,
    mobile_phone    TEXT,
    home_address    TEXT,
    location        TEXT NOT NULL,
    employment_type TEXT NOT NULL DEFAULT 'full_time',
    start_date      DATE NOT NULL,
    status          TEXT NOT NULL DEFAULT 'active'
);

CREATE TABLE IF NOT EXISTS leave_balances (
    employee_code TEXT NOT NULL REFERENCES employees(employee_code) ON DELETE CASCADE,
    year          INTEGER NOT NULL,
    leave_type    TEXT NOT NULL CHECK (leave_type IN ('annual', 'sick', 'casual')),
    entitled_days NUMERIC(5, 1) NOT NULL,
    used_days     NUMERIC(5, 1) NOT NULL DEFAULT 0,
    PRIMARY KEY (employee_code, year, leave_type)
);

CREATE SEQUENCE IF NOT EXISTS ticket_seq START 1001;

CREATE TABLE IF NOT EXISTS tickets (
    ticket_id    TEXT PRIMARY KEY DEFAULT ('TKT-' || nextval('ticket_seq')),
    employee_code TEXT REFERENCES employees(employee_code),
    category     TEXT NOT NULL DEFAULT 'it' CHECK (category IN ('hr', 'it')),
    subject      TEXT NOT NULL,
    description  TEXT NOT NULL DEFAULT '',
    priority     TEXT NOT NULL DEFAULT 'P3' CHECK (priority IN ('P1', 'P2', 'P3', 'P4')),
    status       TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'resolved', 'closed')),
    provider     TEXT NOT NULL DEFAULT 'mock',
    external_id  TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_tickets_employee ON tickets(employee_code);

-- Seed employees. Sensitive columns (personal_email, mobile_phone, home_address)
-- exist so the output guardrail can be demonstrated; the agent never returns
-- them without redaction.
INSERT INTO employees
    (employee_code, full_name, department, job_title, manager_code, work_email, personal_email, mobile_phone, home_address, location, employment_type, start_date, status)
VALUES
    ('E101', 'Priya Sharma',   'Engineering',     'Staff Software Engineer', 'E105', 'priya.sharma@acme.com',   'priya.sharma.in@gmail.com',  '+91 98200 41123',   '14 Palm Grove, Bengaluru 560001',        'Bengaluru', 'full_time', '2021-03-15', 'active'),
    ('E102', 'Rahul Verma',    'Engineering',     'Software Engineer',       'E101', 'rahul.verma@acme.com',    'rahul.verma92@gmail.com',    '+91 98765 43210',   '22 Lake View Road, Pune 411001',         'Pune',      'full_time', '2023-07-10', 'active'),
    ('E103', 'Sofia Reyes',    'IT',              'IT Systems Administrator','E108', 'sofia.reyes@acme.com',    'sofia.reyes.mail@outlook.com','+1 (415) 555-0132', '880 Cedar Street, San Francisco 94107',  'San Francisco', 'full_time', '2022-01-24', 'active'),
    ('E104', 'Daniel Kim',     'Finance',         'Financial Analyst',       'E109', 'daniel.kim@acme.com',     'dkim.finance@gmail.com',     '+1 (212) 555-0187', '310 Hudson Ave, New York 10013',         'New York',  'full_time', '2022-09-05', 'active'),
    ('E105', 'Aisha Khan',     'People Operations', 'HR Business Partner',   NULL,   'aisha.khan@acme.com',     'aisha.khan.hr@gmail.com',    '+44 7700 900123',   '5 Camden Mews, London NW1 9AB',          'London',    'full_time', '2020-05-18', 'active'),
    ('E106', 'Marcus Chen',    'Sales',           'Account Executive',       NULL,   'marcus.chen@acme.com',    'marcus.chen.sf@gmail.com',   '+1 (415) 555-0164', '1200 Market St, San Francisco 94102',    'San Francisco', 'full_time', '2023-02-01', 'active'),
    ('E107', 'Elena Petrova',  'Engineering',     'QA Engineer',             'E101', 'elena.petrova@acme.com',  'elena.petrova.qa@gmail.com', '+1 (206) 555-0119', '77 Pine Street, Seattle 98101',          'Seattle',   'full_time', '2024-04-22', 'active'),
    ('E108', 'James Okafor',   'IT',              'IT Support Specialist',   NULL,   'james.okafor@acme.com',   'j.okafor.home@yahoo.com',    '+1 (512) 555-0143', '45 Congress Ave, Austin 78701',          'Austin',    'full_time', '2021-11-08', 'active'),
    ('E109', 'Laura Rossi',    'Marketing',       'Marketing Manager',       NULL,   'laura.rossi@acme.com',    'laura.rossi.mkt@gmail.com',  '+39 333 123 4567',  'Via Torino 18, Milan 20123',             'Milan',     'full_time', '2022-06-13', 'active'),
    ('E110', 'Tom Becker',     'Sales',           'Sales Development Rep',   'E106', 'tom.becker@acme.com',     'tom.becker.sdr@gmail.com',   '+49 151 2345 6789', 'Kastanienallee 9, Berlin 10435',         'Berlin',    'full_time', '2025-01-06', 'active');

ALTER TABLE employees DROP CONSTRAINT IF EXISTS fk_employees_manager;
ALTER TABLE employees ADD CONSTRAINT fk_employees_manager FOREIGN KEY (manager_code) REFERENCES employees(employee_code);

-- Leave balances for 2026 (current year) and 2025 (history).
INSERT INTO leave_balances (employee_code, year, leave_type, entitled_days, used_days) VALUES
    ('E101', 2026, 'annual', 24, 8),  ('E101', 2026, 'sick', 10, 1),  ('E101', 2026, 'casual', 5, 2),
    ('E101', 2025, 'annual', 24, 22), ('E101', 2025, 'sick', 10, 3),  ('E101', 2025, 'casual', 5, 5),
    ('E102', 2026, 'annual', 24, 11), ('E102', 2026, 'sick', 10, 3),  ('E102', 2026, 'casual', 5, 1),
    ('E102', 2025, 'annual', 24, 20), ('E102', 2025, 'sick', 10, 5),  ('E102', 2025, 'casual', 5, 4),
    ('E103', 2026, 'annual', 24, 6),  ('E103', 2026, 'sick', 10, 2),  ('E103', 2026, 'casual', 5, 0),
    ('E104', 2026, 'annual', 24, 14), ('E104', 2026, 'sick', 10, 0),  ('E104', 2026, 'casual', 5, 3),
    ('E105', 2026, 'annual', 24, 9),  ('E105', 2026, 'sick', 10, 4),  ('E105', 2026, 'casual', 5, 2),
    ('E105', 2025, 'annual', 24, 19), ('E105', 2025, 'sick', 10, 6),  ('E105', 2025, 'casual', 5, 1),
    ('E106', 2026, 'annual', 24, 18), ('E106', 2026, 'sick', 10, 1),  ('E106', 2026, 'casual', 5, 5),
    ('E107', 2026, 'annual', 18, 5),  ('E107', 2026, 'sick', 10, 2),  ('E107', 2026, 'casual', 5, 1),
    ('E108', 2026, 'annual', 24, 4),  ('E108', 2026, 'sick', 10, 0),  ('E108', 2026, 'casual', 5, 0),
    ('E109', 2026, 'annual', 24, 12), ('E109', 2026, 'sick', 10, 5),  ('E109', 2026, 'casual', 5, 2),
    ('E110', 2026, 'annual', 22, 7),  ('E110', 2026, 'sick', 10, 2),  ('E110', 2026, 'casual', 5, 1);

-- A few existing tickets.
INSERT INTO tickets (ticket_id, employee_code, category, subject, description, priority, status)
VALUES
    ('TKT-1001', 'E102', 'it', 'VPN disconnects every 10 minutes', 'GlobalProtect VPN drops every 10 minutes on home Wi-Fi.', 'P3', 'in_progress'),
    ('TKT-1002', 'E103', 'it', 'Request extra monitor for desk',    'Second monitor for the new desk on floor 3.',              'P4', 'open'),
    ('TKT-1003', 'E104', 'hr', 'Question about 2025 tax form',      'Need the annual tax summary document for 2025.',           'P4', 'resolved');

-- The seeded tickets used fixed IDs, so move the sequence past them.
SELECT setval('ticket_seq', 1003);
