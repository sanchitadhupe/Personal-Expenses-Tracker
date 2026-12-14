"""
database/db_manager.py
Handles SQLite connection lifecycle and table creation.

Beginner note:
  - g is Flask's per-request global storage. Each HTTP request gets its own DB connection.
  - current_app gives access to the Flask app config from anywhere.
  - The schema uses CHECK constraints so the DB itself rejects bad data.
"""
import sqlite3
import click
from flask import g, current_app


# ---------------------------------------------------------------------------
# Connection helpers
# ---------------------------------------------------------------------------

def get_db():
    """Return (or open) the SQLite connection for the current request."""
    if "db" not in g:
        g.db = sqlite3.connect(
            current_app.config["DATABASE"],
            detect_types=sqlite3.PARSE_DECLTYPES,
        )
        g.db.row_factory = sqlite3.Row   # rows behave like dicts
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA journal_mode = WAL")   # better concurrent reads
    return g.db


def close_db(e=None):
    """Close the DB connection at the end of each request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


# ---------------------------------------------------------------------------
# Schema creation
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
-- ── App Users (authentication) ────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS app_users (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL,
    email        TEXT    UNIQUE NOT NULL,
    mobile       TEXT,                         -- E.164 e.g. +919876543210
    is_verified  INTEGER NOT NULL DEFAULT 0,   -- 1 after email OTP confirmed
    created_at   TEXT DEFAULT (datetime('now'))
);

-- ── App OTPs (login/register verification) ────────────────────────────────
CREATE TABLE IF NOT EXISTS app_otp (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    email      TEXT    NOT NULL,
    otp_code   TEXT    NOT NULL,
    expires_at TEXT    NOT NULL,
    is_used    INTEGER NOT NULL DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now'))
);

-- ── Transactions ─────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS transactions (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id              TEXT    UNIQUE NOT NULL,
    date                        TEXT    NOT NULL,
    expense_type                TEXT    NOT NULL
                                    CHECK(expense_type IN ('Daily', 'Festival')),
    festival                    TEXT,
    category                    TEXT    NOT NULL,
    item_or_purpose             TEXT,
    quantity                    REAL,
    amount_inr                  REAL    NOT NULL CHECK(amount_inr > 0),
    payment_mode                TEXT    NOT NULL
                                    CHECK(payment_mode IN (
                                        'Cash','UPI','Debit Card',
                                        'Credit Card','Net Banking')),
    planned_or_actual           TEXT    NOT NULL DEFAULT 'Actual'
                                    CHECK(planned_or_actual IN ('Planned','Actual')),
    essential_or_discretionary  TEXT    NOT NULL DEFAULT 'Essential'
                                    CHECK(essential_or_discretionary IN (
                                        'Essential','Discretionary')),
    notes                       TEXT,
    is_sample_data              INTEGER NOT NULL DEFAULT 0,
    created_at                  TEXT    DEFAULT (datetime('now')),
    updated_at                  TEXT    DEFAULT (datetime('now'))
);

-- ── Monthly budgets (user-created, separate from the Excel file) ──────────
CREATE TABLE IF NOT EXISTS monthly_budgets (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    year         INTEGER NOT NULL,
    month        INTEGER NOT NULL CHECK(month BETWEEN 1 AND 12),
    total_budget REAL    NOT NULL CHECK(total_budget > 0),
    notes        TEXT,
    created_at   TEXT DEFAULT (datetime('now')),
    UNIQUE(year, month)
);

-- ── Festival-specific budgets ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS festival_budgets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    festival_name TEXT    NOT NULL,
    year          INTEGER NOT NULL,
    total_budget  REAL    NOT NULL CHECK(total_budget > 0),
    notes         TEXT,
    created_at    TEXT DEFAULT (datetime('now')),
    UNIQUE(festival_name, year)
);

-- ── Category-level monthly budgets ───────────────────────────────────────
CREATE TABLE IF NOT EXISTS category_budgets (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    year       INTEGER NOT NULL,
    month      INTEGER NOT NULL CHECK(month BETWEEN 1 AND 12),
    category   TEXT    NOT NULL,
    budget_amt REAL    NOT NULL CHECK(budget_amt > 0),
    created_at TEXT DEFAULT (datetime('now')),
    UNIQUE(year, month, category)
);

-- ── SMS Users ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS sms_users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    mobile        TEXT    UNIQUE NOT NULL,          -- E.164 e.g. +919876543210
    name          TEXT    NOT NULL DEFAULT 'User',
    email         TEXT,                             -- for email OTP delivery
    is_verified   INTEGER NOT NULL DEFAULT 0,       -- 1 after OTP confirmed
    consent_given INTEGER NOT NULL DEFAULT 0,       -- explicit opt-in
    is_active     INTEGER NOT NULL DEFAULT 1,       -- master on/off switch
    created_at    TEXT DEFAULT (datetime('now')),
    verified_at   TEXT
);

-- ── OTP store ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS sms_otp (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    mobile      TEXT    NOT NULL,
    otp_code    TEXT    NOT NULL,
    expires_at  TEXT    NOT NULL,               -- ISO datetime
    is_used     INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT DEFAULT (datetime('now'))
);

-- ── Per-user notification preferences ─────────────────────────────────────
CREATE TABLE IF NOT EXISTS sms_preferences (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    mobile                  TEXT    UNIQUE NOT NULL,
    festival_reminder       INTEGER NOT NULL DEFAULT 1,   -- days before festival
    festival_reminder_days  INTEGER NOT NULL DEFAULT 3,
    budget_80_alert         INTEGER NOT NULL DEFAULT 1,
    budget_exceeded_alert   INTEGER NOT NULL DEFAULT 1,
    low_balance_alert       INTEGER NOT NULL DEFAULT 1,
    low_balance_threshold   REAL    NOT NULL DEFAULT 500, -- ₹ remaining
    daily_summary           INTEGER NOT NULL DEFAULT 0,
    daily_summary_time      TEXT    NOT NULL DEFAULT '20:00',
    monthly_summary         INTEGER NOT NULL DEFAULT 1,
    custom_alert            INTEGER NOT NULL DEFAULT 0,
    custom_alert_amount     REAL    NOT NULL DEFAULT 1000,
    updated_at              TEXT DEFAULT (datetime('now'))
);

-- ── Spending Goals ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS spending_goals (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    year         INTEGER NOT NULL,
    month        INTEGER NOT NULL CHECK(month BETWEEN 1 AND 12),
    goal_amount  REAL    NOT NULL CHECK(goal_amount > 0),
    updated_at   TEXT DEFAULT (datetime('now')),
    UNIQUE(year, month)
);

-- ── SMS delivery log (prevents duplicates) ────────────────────────────────
CREATE TABLE IF NOT EXISTS sms_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    mobile       TEXT    NOT NULL,
    alert_type   TEXT    NOT NULL,   -- budget_80 | budget_exceeded | festival | etc.
    alert_key    TEXT    NOT NULL,   -- unique key e.g. "budget_80_2025_10"
    message      TEXT    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'sent',   -- sent | failed
    error_msg    TEXT,
    sent_at      TEXT DEFAULT (datetime('now')),
    UNIQUE(mobile, alert_key)        -- prevents duplicate SMS for same event
);
-- ── Custom Categories (user-managed list) ────────────────────────────────
CREATE TABLE IF NOT EXISTS custom_categories (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT    UNIQUE NOT NULL,
    created_at TEXT DEFAULT (datetime('now'))
);

-- ── Import History Log ────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS import_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    filename     TEXT    NOT NULL,
    bank_format  TEXT    NOT NULL DEFAULT 'standard',
    rows_total   INTEGER NOT NULL DEFAULT 0,
    rows_inserted INTEGER NOT NULL DEFAULT 0,
    rows_skipped  INTEGER NOT NULL DEFAULT 0,
    rows_error    INTEGER NOT NULL DEFAULT 0,
    status       TEXT    NOT NULL DEFAULT 'success',  -- success | partial | failed
    error_detail TEXT,
    imported_at  TEXT DEFAULT (datetime('now'))
);
"""


def init_db():
    """Create all tables if they don't exist yet."""
    db = get_db()
    db.executescript(SCHEMA_SQL)
    # Migration: add email column to sms_users if it doesn't exist yet
    cols = [r[1] for r in db.execute("PRAGMA table_info(sms_users)").fetchall()]
    if "email" not in cols:
        db.execute("ALTER TABLE sms_users ADD COLUMN email TEXT")
    # Migration: add mobile column to app_users if it doesn't exist yet
    user_cols = [r[1] for r in db.execute("PRAGMA table_info(app_users)").fetchall()]
    if "mobile" not in user_cols:
        db.execute("ALTER TABLE app_users ADD COLUMN mobile TEXT")
    db.commit()


# ---------------------------------------------------------------------------
# Flask CLI command:  flask init-db
# ---------------------------------------------------------------------------

@click.command("init-db")
def init_db_command():
    """Clear existing data and create fresh tables."""
    init_db()
    click.echo("Database initialised.")


def register_db(app):
    """
    Called from app.py to wire the DB into the Flask app.
    - Registers the teardown hook (auto-close connection).
    - Registers the 'flask init-db' CLI command.
    """
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
