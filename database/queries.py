"""
database/queries.py
All parameterised SQL queries in one place.

Beginner note:
  - NEVER use f-strings or string concatenation to build SQL — that causes
    SQL injection bugs.  Always use '?' placeholders and pass a tuple/list.
  - sqlite3.Row rows support both row['column_name'] and row[index] access.
"""
from .db_manager import get_db


# ── Festival name auto-inference map ─────────────────────────────────────────
# Maps (month, category_keywords) → festival name.
# Used during Excel import to populate the 'festival' column automatically.
FESTIVAL_MAP = {
    (1,  frozenset(["kite", "til-gul", "festival snacks", "clothes"])): "Makar Sankranti",
    (3,  frozenset(["colours", "water balloons", "sweets"])): "Holi",
    (3,  frozenset(["gudi materials", "flowers", "puja samagri", "special meal"])): "Gudi Padwa",
    (4,  frozenset(["gold", "sweets", "puja samagri"])): "Akshaya Tritiya",
    (6,  frozenset(["bangles", "fruits", "puja samagri"])): "Vat Purnima",
    (7,  frozenset(["books", "flowers"])): "Guru Purnima",
    (8,  frozenset(["rakhi", "gift for sibling", "sweets", "travel"])): "Raksha Bandhan",
    (8,  frozenset(["ganesh idol", "modak", "puja", "flowers", "guests"])): "Ganesh Chaturthi",
    (9,  frozenset(["fasting", "puja", "clothes"])): "Navratri/Dasara",
    (10, frozenset(["apta leaves", "flowers", "clothes"])): "Dasara",
    (10, frozenset(["rangoli colours", "lighting", "faral ingredients",
                    "firecrackers", "diyas", "gifts", "sweets"])): "Diwali",
    (12, frozenset(["decorations", "cake", "gift", "snacks"])): "Christmas",
}


def infer_festival(month: int, category: str) -> str | None:
    """Return a festival name for a Festival-type transaction, or None."""
    cat_lower = category.lower()
    for (m, keywords), festival in FESTIVAL_MAP.items():
        if m == month and cat_lower in keywords:
            return festival
    # Fallback: just use month-based name
    month_festivals = {
        1: "Makar Sankranti", 3: "Holi/Gudi Padwa", 4: "Akshaya Tritiya",
        6: "Vat Purnima", 7: "Guru Purnima", 8: "Raksha Bandhan/Ganesh Chaturthi",
        9: "Navratri/Dasara", 10: "Diwali", 12: "Christmas",
    }
    return month_festivals.get(month)


# ── Transactions ──────────────────────────────────────────────────────────────

def insert_transaction(data: dict) -> int:
    """Insert one transaction row. Returns the new rowid."""
    db = get_db()
    cur = db.execute("""
        INSERT INTO transactions
            (transaction_id, date, expense_type, festival, category,
             item_or_purpose, quantity, amount_inr, payment_mode,
             planned_or_actual, essential_or_discretionary, notes, is_sample_data)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        data["transaction_id"], data["date"], data["expense_type"],
        data.get("festival"), data["category"], data.get("item_or_purpose"),
        data.get("quantity"), data["amount_inr"], data["payment_mode"],
        data.get("planned_or_actual", "Actual"),
        data.get("essential_or_discretionary", "Essential"),
        data.get("notes"), data.get("is_sample_data", 0),
    ))
    db.commit()
    return cur.lastrowid


def update_transaction(txn_id: str, data: dict):
    """Update an existing transaction by its transaction_id string."""
    db = get_db()
    db.execute("""
        UPDATE transactions
        SET date=?, expense_type=?, festival=?, category=?, item_or_purpose=?,
            quantity=?, amount_inr=?, payment_mode=?, planned_or_actual=?,
            essential_or_discretionary=?, notes=?,
            updated_at=datetime('now')
        WHERE transaction_id=?
    """, (
        data["date"], data["expense_type"], data.get("festival"),
        data["category"], data.get("item_or_purpose"), data.get("quantity"),
        data["amount_inr"], data["payment_mode"],
        data.get("planned_or_actual", "Actual"),
        data.get("essential_or_discretionary", "Essential"),
        data.get("notes"), txn_id,
    ))
    db.commit()


def delete_transaction(txn_id: str):
    """Delete a transaction by its transaction_id string."""
    db = get_db()
    db.execute("DELETE FROM transactions WHERE transaction_id=?", (txn_id,))
    db.commit()


def get_transaction(txn_id: str):
    """Return a single transaction row dict or None."""
    db = get_db()
    return db.execute(
        "SELECT * FROM transactions WHERE transaction_id=?", (txn_id,)
    ).fetchone()


def get_all_transactions(filters: dict | None = None):
    """
    Return transactions, optionally filtered.
    filters keys: date_from, date_to, expense_type, category, payment_mode, search
    """
    db = get_db()
    query = "SELECT * FROM transactions WHERE 1=1"
    params = []
    if filters:
        if filters.get("date_from"):
            query += " AND date >= ?"
            params.append(filters["date_from"])
        if filters.get("date_to"):
            query += " AND date <= ?"
            params.append(filters["date_to"])
        if filters.get("expense_type") and filters["expense_type"] != "All":
            query += " AND expense_type = ?"
            params.append(filters["expense_type"])
        if filters.get("category") and filters["category"] != "All":
            query += " AND category = ?"
            params.append(filters["category"])
        if filters.get("payment_mode") and filters["payment_mode"] != "All":
            query += " AND payment_mode = ?"
            params.append(filters["payment_mode"])
        if filters.get("search"):
            query += " AND (category LIKE ? OR item_or_purpose LIKE ? OR notes LIKE ?)"
            s = f"%{filters['search']}%"
            params.extend([s, s, s])
        if filters.get("amount_min"):
            try:
                query += " AND amount_inr >= ?"
                params.append(float(filters["amount_min"]))
            except (ValueError, TypeError):
                pass
        if filters.get("amount_max"):
            try:
                query += " AND amount_inr <= ?"
                params.append(float(filters["amount_max"]))
            except (ValueError, TypeError):
                pass
    query += " ORDER BY date DESC, id DESC"
    return db.execute(query, params).fetchall()


def transaction_id_exists(txn_id: str) -> bool:
    db = get_db()
    row = db.execute(
        "SELECT 1 FROM transactions WHERE transaction_id=?", (txn_id,)
    ).fetchone()
    return row is not None


def get_next_transaction_id() -> str:
    """Generate the next TXNxxxxx ID."""
    db = get_db()
    row = db.execute(
        "SELECT transaction_id FROM transactions ORDER BY transaction_id DESC LIMIT 1"
    ).fetchone()
    if not row:
        return "TXN00001"
    last_num = int(row["transaction_id"].replace("TXN", ""))
    return f"TXN{last_num + 1:05d}"


# ── Summary / aggregation queries ────────────────────────────────────────────

def get_kpi_summary(date_from: str = None, date_to: str = None) -> dict:
    db = get_db()
    base = "FROM transactions WHERE 1=1"
    params = []
    if date_from:
        base += " AND date >= ?"
        params.append(date_from)
    if date_to:
        base += " AND date <= ?"
        params.append(date_to)

    totals = db.execute(f"""
        SELECT
            COUNT(*)                                         AS total_count,
            COALESCE(SUM(amount_inr),0)                      AS grand_total,
            COALESCE(SUM(CASE WHEN expense_type='Daily'   THEN amount_inr END),0) AS daily_total,
            COALESCE(SUM(CASE WHEN expense_type='Festival'THEN amount_inr END),0) AS festival_total,
            COALESCE(AVG(amount_inr),0)                      AS avg_amount,
            COALESCE(MAX(amount_inr),0)                      AS max_amount,
            COALESCE(MIN(amount_inr),0)                      AS min_amount
        {base}
    """, params).fetchone()
    return dict(totals)


def get_monthly_trend(year: int = 2025):
    db = get_db()
    return db.execute("""
        SELECT strftime('%m', date) AS month,
               SUM(amount_inr)      AS total,
               expense_type
        FROM transactions
        WHERE strftime('%Y', date) = ?
        GROUP BY month, expense_type
        ORDER BY month
    """, (str(year),)).fetchall()


def get_category_summary(expense_type: str = None, date_from: str = None, date_to: str = None):
    db = get_db()
    q = "SELECT category, SUM(amount_inr) AS total, COUNT(*) AS count FROM transactions WHERE 1=1"
    p = []
    if expense_type and expense_type != "All":
        q += " AND expense_type=?"; p.append(expense_type)
    if date_from:
        q += " AND date>=?"; p.append(date_from)
    if date_to:
        q += " AND date<=?"; p.append(date_to)
    q += " GROUP BY category ORDER BY total DESC"
    return db.execute(q, p).fetchall()


def get_payment_mode_summary(date_from: str = None, date_to: str = None):
    db = get_db()
    q = "SELECT payment_mode, SUM(amount_inr) AS total, COUNT(*) AS count FROM transactions WHERE 1=1"
    p = []
    if date_from: q += " AND date>=?"; p.append(date_from)
    if date_to:   q += " AND date<=?"; p.append(date_to)
    q += " GROUP BY payment_mode ORDER BY total DESC"
    return db.execute(q, p).fetchall()


def get_essential_discretionary_summary(date_from: str = None, date_to: str = None):
    db = get_db()
    q = "SELECT essential_or_discretionary AS type, SUM(amount_inr) AS total, COUNT(*) AS count FROM transactions WHERE 1=1"
    p = []
    if date_from: q += " AND date>=?"; p.append(date_from)
    if date_to:   q += " AND date<=?"; p.append(date_to)
    q += " GROUP BY essential_or_discretionary"
    return db.execute(q, p).fetchall()


def get_festival_summary():
    db = get_db()
    return db.execute("""
        SELECT festival,
               SUM(amount_inr)  AS total,
               COUNT(*)          AS count,
               MIN(date)         AS start_date,
               MAX(date)         AS end_date
        FROM transactions
        WHERE expense_type='Festival' AND festival IS NOT NULL
        GROUP BY festival
        ORDER BY total DESC
    """).fetchall()


def get_daily_trend(date_from: str = None, date_to: str = None):
    db = get_db()
    q = "SELECT date, SUM(amount_inr) AS total FROM transactions WHERE expense_type='Daily'"
    p = []
    if date_from: q += " AND date>=?"; p.append(date_from)
    if date_to:   q += " AND date<=?"; p.append(date_to)
    q += " GROUP BY date ORDER BY date"
    return db.execute(q, p).fetchall()


def get_unique_categories() -> list[str]:
    db = get_db()
    rows = db.execute("SELECT DISTINCT category FROM transactions ORDER BY category").fetchall()
    return [r["category"] for r in rows]


def get_unique_festivals() -> list[str]:
    db = get_db()
    rows = db.execute(
        "SELECT DISTINCT festival FROM transactions WHERE festival IS NOT NULL ORDER BY festival"
    ).fetchall()
    return [r["festival"] for r in rows]


# ── Budget queries ────────────────────────────────────────────────────────────

def upsert_monthly_budget(year: int, month: int, total_budget: float, notes: str = None):
    db = get_db()
    db.execute("""
        INSERT INTO monthly_budgets (year, month, total_budget, notes)
        VALUES (?,?,?,?)
        ON CONFLICT(year, month) DO UPDATE SET total_budget=excluded.total_budget,
                                                notes=excluded.notes
    """, (year, month, total_budget, notes))
    db.commit()


def upsert_festival_budget(festival_name: str, year: int, total_budget: float, notes: str = None):
    db = get_db()
    db.execute("""
        INSERT INTO festival_budgets (festival_name, year, total_budget, notes)
        VALUES (?,?,?,?)
        ON CONFLICT(festival_name, year) DO UPDATE SET total_budget=excluded.total_budget,
                                                        notes=excluded.notes
    """, (festival_name, year, total_budget, notes))
    db.commit()


def upsert_category_budget(year: int, month: int, category: str, budget_amt: float):
    db = get_db()
    db.execute("""
        INSERT INTO category_budgets (year, month, category, budget_amt)
        VALUES (?,?,?,?)
        ON CONFLICT(year, month, category) DO UPDATE SET budget_amt=excluded.budget_amt
    """, (year, month, category, budget_amt))
    db.commit()


def get_monthly_budget(year: int, month: int):
    db = get_db()
    return db.execute(
        "SELECT * FROM monthly_budgets WHERE year=? AND month=?", (year, month)
    ).fetchone()


def get_festival_budget(festival_name: str, year: int):
    db = get_db()
    return db.execute(
        "SELECT * FROM festival_budgets WHERE festival_name=? AND year=?",
        (festival_name, year)
    ).fetchone()


def get_all_monthly_budgets():
    db = get_db()
    return db.execute(
        "SELECT * FROM monthly_budgets ORDER BY year, month"
    ).fetchall()


def get_all_festival_budgets():
    db = get_db()
    return db.execute(
        "SELECT * FROM festival_budgets ORDER BY year, festival_name"
    ).fetchall()


def get_category_budgets(year: int, month: int):
    db = get_db()
    return db.execute(
        "SELECT * FROM category_budgets WHERE year=? AND month=? ORDER BY category",
        (year, month)
    ).fetchall()


def delete_monthly_budget(year: int, month: int):
    db = get_db()
    db.execute("DELETE FROM monthly_budgets WHERE year=? AND month=?", (year, month))
    db.commit()


def delete_festival_budget(festival_name: str, year: int):
    db = get_db()
    db.execute(
        "DELETE FROM festival_budgets WHERE festival_name=? AND year=?",
        (festival_name, year)
    )
    db.commit()


# ── Custom Categories ─────────────────────────────────────────────────────────

def get_custom_categories() -> list[str]:
    """Return all user-defined category names, sorted."""
    db = get_db()
    rows = db.execute("SELECT name FROM custom_categories ORDER BY name").fetchall()
    return [r["name"] for r in rows]


def add_custom_category(name: str) -> bool:
    """Insert a new custom category. Returns False if it already exists."""
    db = get_db()
    try:
        db.execute("INSERT INTO custom_categories (name) VALUES (?)", (name,))
        db.commit()
        return True
    except Exception:
        return False


def rename_custom_category(old_name: str, new_name: str):
    """Rename a category everywhere: custom_categories table + all transactions."""
    db = get_db()
    db.execute("UPDATE custom_categories SET name=? WHERE name=?", (new_name, old_name))
    db.execute("UPDATE transactions SET category=? WHERE category=?", (new_name, old_name))
    db.commit()


def delete_custom_category(name: str):
    """Delete a custom category (transactions keep their category text)."""
    db = get_db()
    db.execute("DELETE FROM custom_categories WHERE name=?", (name,))
    db.commit()


# ── Import History Log ────────────────────────────────────────────────────────

def log_import(filename: str, bank_format: str, rows_total: int,
               rows_inserted: int, rows_skipped: int, rows_error: int,
               status: str, error_detail: str = None):
    db = get_db()
    db.execute("""
        INSERT INTO import_log
            (filename, bank_format, rows_total, rows_inserted, rows_skipped,
             rows_error, status, error_detail)
        VALUES (?,?,?,?,?,?,?,?)
    """, (filename, bank_format, rows_total, rows_inserted,
          rows_skipped, rows_error, status, error_detail))
    db.commit()


def get_import_history(limit: int = 20) -> list:
    db = get_db()
    return db.execute(
        "SELECT * FROM import_log ORDER BY imported_at DESC LIMIT ?", (limit,)
    ).fetchall()


# ── Daily Analysis – unique chart queries ─────────────────────────────────────

def get_day_of_week_summary(date_from: str, date_to: str) -> list:
    """Return total spending grouped by day-of-week (0=Mon … 6=Sun) for Daily expenses."""
    db = get_db()
    return db.execute("""
        SELECT
            CAST(strftime('%w', date) AS INTEGER) AS dow_num,
            CASE strftime('%w', date)
                WHEN '0' THEN 'Sun' WHEN '1' THEN 'Mon' WHEN '2' THEN 'Tue'
                WHEN '3' THEN 'Wed' WHEN '4' THEN 'Thu' WHEN '5' THEN 'Fri'
                WHEN '6' THEN 'Sat'
            END AS day_name,
            SUM(amount_inr) AS total,
            COUNT(*)        AS txn_count
        FROM transactions
        WHERE expense_type = 'Daily'
          AND date >= ? AND date <= ?
        GROUP BY dow_num
        ORDER BY dow_num
    """, (date_from, date_to)).fetchall()


def get_top_spending_days(date_from: str, date_to: str, limit: int = 7) -> list:
    """Return the highest single-day spend dates for Daily expenses."""
    db = get_db()
    return db.execute("""
        SELECT date, SUM(amount_inr) AS total, COUNT(*) AS txn_count
        FROM transactions
        WHERE expense_type = 'Daily'
          AND date >= ? AND date <= ?
        GROUP BY date
        ORDER BY total DESC
        LIMIT ?
    """, (date_from, date_to, limit)).fetchall()


def get_weekly_trend(date_from: str, date_to: str) -> list:
    """Return spending grouped by ISO week number for Daily expenses."""
    db = get_db()
    return db.execute("""
        SELECT
            strftime('%Y-W%W', date) AS week_label,
            SUM(amount_inr)          AS total
        FROM transactions
        WHERE expense_type = 'Daily'
          AND date >= ? AND date <= ?
        GROUP BY week_label
        ORDER BY week_label
        LIMIT 20
    """, (date_from, date_to)).fetchall()
