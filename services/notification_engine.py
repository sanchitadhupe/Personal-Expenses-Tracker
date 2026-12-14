"""
services/notification_engine.py
All 7 SMS alert types for the Personal Expense Tracker.

Each function:
  1. Checks user preferences before doing anything.
  2. Builds a unique alert_key → duplicate guard in sms_log prevents resend.
  3. Calls send_sms() which handles Twilio delivery.

Alert types and their unique key format:
  festival_reminder  → festival_reminder_{festival}_{date}
  budget_80          → budget_80_{year}_{month}
  budget_exceeded    → budget_exceeded_{year}_{month}
  low_balance        → low_balance_{year}_{month}_{day}
  daily_summary      → daily_summary_{date}
  monthly_summary    → monthly_summary_{year}_{month}
  custom_alert       → custom_alert_{year}_{month}_{day}
"""
from datetime import datetime, date, timedelta
from database.db_manager import get_db
from services.sms_service import send_sms
from services.sms_queries import get_all_active_verified_users, get_preferences

# ── Indian festival calendar 2025 ─────────────────────────────────────────────
FESTIVALS_2025 = [
    {"name": "Makar Sankranti",            "date": date(2025,  1, 14)},
    {"name": "Republic Day",               "date": date(2025,  1, 26)},
    {"name": "Maha Shivratri",             "date": date(2025,  2, 26)},
    {"name": "Holi",                       "date": date(2025,  3, 14)},
    {"name": "Gudi Padwa",                 "date": date(2025,  3, 30)},
    {"name": "Ram Navami",                 "date": date(2025,  4,  6)},
    {"name": "Akshaya Tritiya",            "date": date(2025,  4, 30)},
    {"name": "Eid ul-Fitr",                "date": date(2025,  3, 31)},
    {"name": "Buddha Purnima",             "date": date(2025,  5, 12)},
    {"name": "Vat Purnima",                "date": date(2025,  6, 11)},
    {"name": "Eid ul-Adha",                "date": date(2025,  6,  7)},
    {"name": "Guru Purnima",               "date": date(2025,  7, 10)},
    {"name": "Independence Day",           "date": date(2025,  8, 15)},
    {"name": "Raksha Bandhan",             "date": date(2025,  8,  9)},
    {"name": "Janmashtami",                "date": date(2025,  8, 16)},
    {"name": "Ganesh Chaturthi",           "date": date(2025,  8, 27)},
    {"name": "Navratri (Start)",           "date": date(2025, 10,  2)},
    {"name": "Dasara / Dussehra",          "date": date(2025, 10,  2)},
    {"name": "Diwali",                     "date": date(2025, 10, 20)},
    {"name": "Bhai Dooj",                  "date": date(2025, 10, 23)},
    {"name": "Guru Nanak Jayanti",         "date": date(2025, 11,  5)},
    {"name": "Christmas",                  "date": date(2025, 12, 25)},
    {"name": "New Year's Eve",             "date": date(2025, 12, 31)},
]


def _fmt_inr(amount: float) -> str:
    """Simple Indian rupee format without external dependency."""
    s   = str(int(abs(amount)))
    dec = f"{amount - int(amount):.2f}"[1:]
    if len(s) <= 3:
        return f"Rs.{s}{dec}"
    last3 = s[-3:]
    rest  = s[:-3]
    groups = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    groups.insert(0, rest)
    return f"Rs.{','.join(groups)},{last3}{dec}"


def _get_monthly_actual(year: int, month: int) -> float:
    db  = get_db()
    row = db.execute("""
        SELECT COALESCE(SUM(amount_inr), 0) AS total
        FROM transactions
        WHERE strftime('%Y', date)=? AND strftime('%m', date)=?
    """, (str(year), str(month).zfill(2))).fetchone()
    return row["total"] if row else 0.0


def _get_monthly_budget(year: int, month: int) -> float | None:
    db  = get_db()
    row = db.execute(
        "SELECT total_budget FROM monthly_budgets WHERE year=? AND month=?",
        (year, month)
    ).fetchone()
    return row["total_budget"] if row else None


def _get_todays_total() -> float:
    db  = get_db()
    today = date.today().isoformat()
    row = db.execute(
        "SELECT COALESCE(SUM(amount_inr),0) AS total FROM transactions WHERE date=?",
        (today,)
    ).fetchone()
    return row["total"] if row else 0.0


def _get_top_categories_this_month(year: int, month: int, n: int = 3) -> list:
    db = get_db()
    rows = db.execute("""
        SELECT category, SUM(amount_inr) AS total
        FROM transactions
        WHERE strftime('%Y', date)=? AND strftime('%m', date)=?
        GROUP BY category ORDER BY total DESC LIMIT ?
    """, (str(year), str(month).zfill(2), n)).fetchall()
    return [(r["category"], r["total"]) for r in rows]


# ── 1. Festival Reminder ──────────────────────────────────────────────────────

def send_festival_reminders():
    """
    Notify users about festivals coming up within their reminder window.
    Runs daily. Skips already-sent reminders (unique alert_key per festival+date).
    """
    today     = date.today()
    users     = get_all_active_verified_users()

    for user in users:
        mobile = user["mobile"]
        email  = user["email"]
        prefs  = get_preferences(mobile)
        if not prefs["festival_reminder"]:
            continue

        days_ahead = int(prefs["festival_reminder_days"])
        window_end = today + timedelta(days=days_ahead)

        for fest in FESTIVALS_2025:
            fd = fest["date"]
            if today <= fd <= window_end:
                alert_key = f"festival_reminder_{fest['name'].replace(' ','_')}_{fd}"
                days_left = (fd - today).days
                when      = "today" if days_left == 0 else f"in {days_left} day(s)"
                msg = (
                    f"Expense Tracker Reminder:\n"
                    f"{fest['name']} is {when} ({fd.strftime('%d %b %Y')}).\n"
                    f"Plan your festival budget in advance to avoid overspending!"
                )
                send_sms(mobile, msg, "festival_reminder", alert_key,
                         recipient_email=email)


# ── 2. Budget 80% Alert ───────────────────────────────────────────────────────

def send_budget_80_alerts():
    """Send alert when monthly spending reaches 80% of budget."""
    today  = date.today()
    year, month = today.year, today.month
    users  = get_all_active_verified_users()

    for user in users:
        mobile = user["mobile"]
        email  = user["email"]
        prefs  = get_preferences(mobile)
        if not prefs["budget_80_alert"]:
            continue

        budget = _get_monthly_budget(year, month)
        if not budget:
            continue

        actual  = _get_monthly_actual(year, month)
        pct     = actual / budget * 100

        if 80 <= pct < 100:
            alert_key = f"budget_80_{year}_{month}"
            remaining = budget - actual
            msg = (
                f"Expense Tracker Alert:\n"
                f"You have used {pct:.1f}% of your {today.strftime('%B')} budget.\n"
                f"Spent: {_fmt_inr(actual)} / Budget: {_fmt_inr(budget)}\n"
                f"Remaining: {_fmt_inr(remaining)}\n"
                f"Tip: Reduce discretionary spending to stay on track."
            )
            send_sms(mobile, msg, "budget_80", alert_key,
                     recipient_email=email)


# ── 3. Budget Exceeded Alert ──────────────────────────────────────────────────

def send_budget_exceeded_alerts():
    """Send alert when monthly spending exceeds 100% of budget."""
    today  = date.today()
    year, month = today.year, today.month
    users  = get_all_active_verified_users()

    for user in users:
        mobile = user["mobile"]
        email  = user["email"]
        prefs  = get_preferences(mobile)
        if not prefs["budget_exceeded_alert"]:
            continue

        budget = _get_monthly_budget(year, month)
        if not budget:
            continue

        actual = _get_monthly_actual(year, month)
        if actual > budget:
            over      = actual - budget
            alert_key = f"budget_exceeded_{year}_{month}"
            msg = (
                f"Expense Tracker ALERT:\n"
                f"You have EXCEEDED your {today.strftime('%B')} budget!\n"
                f"Spent: {_fmt_inr(actual)} | Budget: {_fmt_inr(budget)}\n"
                f"Over by: {_fmt_inr(over)}\n"
                f"Please review and reduce spending immediately."
            )
            send_sms(mobile, msg, "budget_exceeded", alert_key,
                     recipient_email=email)


# ── 4. Low Balance Alert ──────────────────────────────────────────────────────

def send_low_balance_alerts():
    """Send alert when remaining budget drops below user's threshold."""
    today  = date.today()
    year, month = today.year, today.month
    users  = get_all_active_verified_users()

    for user in users:
        mobile = user["mobile"]
        email  = user["email"]
        prefs  = get_preferences(mobile)
        if not prefs["low_balance_alert"]:
            continue

        budget = _get_monthly_budget(year, month)
        if not budget:
            continue

        actual    = _get_monthly_actual(year, month)
        remaining = budget - actual
        threshold = float(prefs["low_balance_threshold"])

        if 0 < remaining < threshold:
            alert_key = f"low_balance_{year}_{month}_{today.day}"
            msg = (
                f"Expense Tracker - Low Budget Warning:\n"
                f"Only {_fmt_inr(remaining)} left for {today.strftime('%B')}.\n"
                f"Spent so far: {_fmt_inr(actual)} of {_fmt_inr(budget)}.\n"
                f"Spend carefully for the rest of the month."
            )
            send_sms(mobile, msg, "low_balance", alert_key,
                     recipient_email=email)


# ── 5. Daily Expense Summary ──────────────────────────────────────────────────

def _get_date_total(target_date: date) -> float:
    """Return total spending for a specific date."""
    db  = get_db()
    row = db.execute(
        "SELECT COALESCE(SUM(amount_inr),0) AS total FROM transactions WHERE date=?",
        (target_date.isoformat(),)
    ).fetchone()
    return row["total"] if row else 0.0


def _get_date_top_categories(target_date: date, n: int = 3) -> list:
    """Return top N categories for a specific date."""
    db   = get_db()
    rows = db.execute("""
        SELECT category, SUM(amount_inr) AS total
        FROM transactions WHERE date=?
        GROUP BY category ORDER BY total DESC LIMIT ?
    """, (target_date.isoformat(), n)).fetchall()
    return [(r["category"], r["total"]) for r in rows]


def send_daily_summaries():
    """
    Send yesterday's spending summary at night (9 PM IST).
    Reports yesterday's data so the full day is complete.
    """
    today     = date.today()
    yesterday = today - timedelta(days=1)
    users     = get_all_active_verified_users()

    for user in users:
        mobile = user["mobile"]
        email  = user["email"]
        prefs  = get_preferences(mobile)
        if not prefs["daily_summary"]:
            continue

        # Report yesterday's spending (day is complete)
        spent     = _get_date_total(yesterday)
        alert_key = f"daily_summary_{yesterday.isoformat()}"

        if spent == 0:
            msg = (
                f"Expense Tracker – Daily Summary\n"
                f"Yesterday ({yesterday.strftime('%d %b %Y')}):\n"
                f"No expenses recorded. Great saving day! 🎉\n"
                f"Keep it up!"
            )
        else:
            year, month = yesterday.year, yesterday.month
            budget      = _get_monthly_budget(year, month)
            actual_mtd  = _get_monthly_actual(year, month)
            top3        = _get_date_top_categories(yesterday, 3)
            top3_lines  = "  " + ", ".join(
                f"{cat} ({_fmt_inr(total)})" for cat, total in top3
            ) if top3 else ""
            budget_line = (
                f"\nMonth-to-date: {_fmt_inr(actual_mtd)}"
                + (f" / {_fmt_inr(budget)}" if budget else "")
            )
            msg = (
                f"Expense Tracker – Daily Summary\n"
                f"Yesterday ({yesterday.strftime('%d %b %Y')}):\n"
                f"Total spent: {_fmt_inr(spent)}"
                f"{budget_line}\n"
                + (f"Top categories:\n{top3_lines}" if top3_lines else "")
            )

        send_sms(mobile, msg, "daily_summary", alert_key,
                 recipient_email=email)


# ── 6. Monthly Expense Summary ────────────────────────────────────────────────

def send_monthly_summaries():
    """
    Send monthly summary on the 1st of every month for the previous month.
    """
    today  = date.today()
    if today.day != 1:
        return   # only runs on the 1st

    # Previous month
    first_of_this = today.replace(day=1)
    last_month    = first_of_this - timedelta(days=1)
    year, month   = last_month.year, last_month.month

    users = get_all_active_verified_users()
    for user in users:
        mobile = user["mobile"]
        email  = user["email"]
        prefs  = get_preferences(mobile)
        if not prefs["monthly_summary"]:
            continue

        actual = _get_monthly_actual(year, month)
        budget = _get_monthly_budget(year, month)
        top3   = _get_top_categories_this_month(year, month, 3)

        top3_lines = "\n".join(
            f"  {i+1}. {cat}: {_fmt_inr(total)}"
            for i, (cat, total) in enumerate(top3)
        )
        budget_line = (
            f"\nBudget: {_fmt_inr(budget)} | "
            f"{'Within budget' if actual <= budget else 'Over budget!'}"
        ) if budget else ""

        alert_key = f"monthly_summary_{year}_{month}"
        msg = (
            f"Expense Tracker - {last_month.strftime('%B %Y')} Summary:\n"
            f"Total Spent: {_fmt_inr(actual)}"
            f"{budget_line}\n"
            f"Top Categories:\n{top3_lines}"
        )
        send_sms(mobile, msg, "monthly_summary", alert_key,
                 recipient_email=email)


# ── 7. Custom Spending Alert ──────────────────────────────────────────────────

def send_custom_alerts():
    """
    Alert when today's spend crosses the user's custom single-day threshold.
    Resets daily — unique key includes the date.
    """
    today  = date.today()
    users  = get_all_active_verified_users()

    for user in users:
        mobile = user["mobile"]
        email  = user["email"]
        prefs  = get_preferences(mobile)
        if not prefs["custom_alert"]:
            continue

        today_total = _get_todays_total()
        threshold   = float(prefs["custom_alert_amount"])

        if today_total >= threshold:
            alert_key = f"custom_alert_{today.isoformat()}"
            msg = (
                f"Expense Tracker Custom Alert:\n"
                f"Your spending today ({today.strftime('%d %b')}) has reached "
                f"{_fmt_inr(today_total)}, crossing your custom limit of "
                f"{_fmt_inr(threshold)}.\n"
                f"Review today's expenses to stay on track."
            )
            send_sms(mobile, msg, "custom_alert", alert_key,
                     recipient_email=email)


# ── Run all alerts (called by scheduler) ─────────────────────────────────────

def run_all_alerts():
    """Called by APScheduler every hour. Each function checks internally."""
    send_festival_reminders()
    send_budget_80_alerts()
    send_budget_exceeded_alerts()
    send_low_balance_alerts()
    send_daily_summaries()
    send_monthly_summaries()
    send_custom_alerts()
