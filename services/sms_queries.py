"""
services/sms_queries.py
All DB queries for SMS users, preferences and logs.
"""
from database.db_manager import get_db


# ── User management ───────────────────────────────────────────────────────────

def get_sms_user(mobile: str):
    return get_db().execute(
        "SELECT * FROM sms_users WHERE mobile=?", (mobile,)
    ).fetchone()


def get_all_active_verified_users():
    """Return all verified, consented, active SMS users."""
    return get_db().execute("""
        SELECT * FROM sms_users
        WHERE is_verified=1 AND consent_given=1 AND is_active=1
    """).fetchall()


def register_sms_user(mobile: str, name: str, email: str = None) -> bool:
    """
    Insert or update a user record.
    Returns True if new, False if already existed.
    """
    db  = get_db()
    row = get_db().execute(
        "SELECT id FROM sms_users WHERE mobile=?", (mobile,)
    ).fetchone()
    if row:
        db.execute(
            "UPDATE sms_users SET name=?, email=? WHERE mobile=?", (name, email, mobile)
        )
        db.commit()
        return False
    db.execute(
        "INSERT INTO sms_users (mobile, name, email, consent_given) VALUES (?,?,?,1)",
        (mobile, name, email)
    )
    db.commit()
    return True


def deactivate_sms_user(mobile: str):
    db = get_db()
    db.execute("UPDATE sms_users SET is_active=0 WHERE mobile=?", (mobile,))
    db.commit()


def reactivate_sms_user(mobile: str):
    db = get_db()
    db.execute("UPDATE sms_users SET is_active=1 WHERE mobile=?", (mobile,))
    db.commit()


# ── Preferences ───────────────────────────────────────────────────────────────

def get_preferences(mobile: str):
    row = get_db().execute(
        "SELECT * FROM sms_preferences WHERE mobile=?", (mobile,)
    ).fetchone()
    if row:
        return dict(row)
    # Return safe defaults if no prefs row yet
    return {
        "mobile": mobile,
        "festival_reminder":      1, "festival_reminder_days": 3,
        "budget_80_alert":        1, "budget_exceeded_alert":  1,
        "low_balance_alert":      1, "low_balance_threshold":  500.0,
        "daily_summary":          0, "daily_summary_time":     "20:00",
        "monthly_summary":        1,
        "custom_alert":           0, "custom_alert_amount":    1000.0,
    }


def save_preferences(mobile: str, prefs: dict):
    db = get_db()
    db.execute("""
        INSERT INTO sms_preferences
            (mobile, festival_reminder, festival_reminder_days,
             budget_80_alert, budget_exceeded_alert,
             low_balance_alert, low_balance_threshold,
             daily_summary, daily_summary_time,
             monthly_summary, custom_alert, custom_alert_amount)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(mobile) DO UPDATE SET
            festival_reminder      = excluded.festival_reminder,
            festival_reminder_days = excluded.festival_reminder_days,
            budget_80_alert        = excluded.budget_80_alert,
            budget_exceeded_alert  = excluded.budget_exceeded_alert,
            low_balance_alert      = excluded.low_balance_alert,
            low_balance_threshold  = excluded.low_balance_threshold,
            daily_summary          = excluded.daily_summary,
            daily_summary_time     = excluded.daily_summary_time,
            monthly_summary        = excluded.monthly_summary,
            custom_alert           = excluded.custom_alert,
            custom_alert_amount    = excluded.custom_alert_amount,
            updated_at             = datetime('now')
    """, (
        mobile,
        int(prefs.get("festival_reminder",      1)),
        int(prefs.get("festival_reminder_days", 3)),
        int(prefs.get("budget_80_alert",        1)),
        int(prefs.get("budget_exceeded_alert",  1)),
        int(prefs.get("low_balance_alert",      1)),
        float(prefs.get("low_balance_threshold", 500)),
        int(prefs.get("daily_summary",          0)),
        prefs.get("daily_summary_time", "20:00"),
        int(prefs.get("monthly_summary",        1)),
        int(prefs.get("custom_alert",           0)),
        float(prefs.get("custom_alert_amount",  1000)),
    ))
    db.commit()


# ── Log queries ───────────────────────────────────────────────────────────────

def get_sms_log(mobile: str = None, limit: int = 50):
    db = get_db()
    if mobile:
        return db.execute(
            "SELECT * FROM sms_log WHERE mobile=? ORDER BY sent_at DESC LIMIT ?",
            (mobile, limit)
        ).fetchall()
    return db.execute(
        "SELECT * FROM sms_log ORDER BY sent_at DESC LIMIT ?", (limit,)
    ).fetchall()
