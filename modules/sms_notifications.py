"""
modules/sms_notifications.py  –  Email Notification Preferences Blueprint.
Uses the logged-in user's session — no separate register/login needed.
"""
import re
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from database.db_manager import get_db
from services.sms_queries import (
    get_sms_user, register_sms_user, get_preferences, save_preferences,
    get_sms_log, deactivate_sms_user, reactivate_sms_user,
)
from services.sms_service import _credentials_ok

bp = Blueprint("sms", __name__, url_prefix="/sms")


@bp.before_request
def require_login():
    if not session.get("user_email"):
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("auth.login"))


def _get_logged_in_user():
    """Return the app_users row for the current session user."""
    email = session.get("user_email")
    if not email:
        return None
    return get_db().execute("SELECT * FROM app_users WHERE email=?", (email,)).fetchone()


def _ensure_sms_user(app_user) -> str | None:
    """
    Auto-register/sync the app_user into sms_users using their mobile.
    Returns the mobile string or None if no mobile is set.
    """
    mobile = app_user["mobile"]
    if not mobile:
        return None
    register_sms_user(mobile, app_user["name"], app_user["email"])
    # Auto-mark verified since they already passed app login OTP
    db = get_db()
    db.execute(
        "UPDATE sms_users SET is_verified=1, consent_given=1 WHERE mobile=?", (mobile,)
    )
    db.commit()
    return mobile


@bp.route("/")
def index():
    app_user = _get_logged_in_user()
    mobile   = _ensure_sms_user(app_user) if app_user else None
    sms_user = get_sms_user(mobile) if mobile else None
    prefs    = get_preferences(mobile) if sms_user else None
    log      = get_sms_log(mobile, 20) if sms_user else []

    return render_template(
        "sms/index.html",
        app_user=app_user,
        sms_user=sms_user,
        prefs=prefs,
        log=log,
        credentials_ok=_credentials_ok(),
        mobile=mobile,
        active_page="sms",
    )


# ── Preferences ───────────────────────────────────────────────────────────────

@bp.route("/preferences", methods=["POST"])
def save_prefs():
    mobile = request.form.get("mobile", "").strip()
    user   = get_sms_user(mobile)

    if not user or not user["is_verified"]:
        flash("Mobile not verified.", "error")
        return redirect(url_for("sms.index"))

    def chk(name):  # checkbox → 1/0
        return 1 if request.form.get(name) else 0

    prefs = {
        "festival_reminder":      chk("festival_reminder"),
        "festival_reminder_days": int(request.form.get("festival_reminder_days", 3)),
        "budget_80_alert":        chk("budget_80_alert"),
        "budget_exceeded_alert":  chk("budget_exceeded_alert"),
        "low_balance_alert":      chk("low_balance_alert"),
        "low_balance_threshold":  float(request.form.get("low_balance_threshold", 500)),
        "daily_summary":          chk("daily_summary"),
        "daily_summary_time":     request.form.get("daily_summary_time", "20:00"),
        "monthly_summary":        chk("monthly_summary"),
        "custom_alert":           chk("custom_alert"),
        "custom_alert_amount":    float(request.form.get("custom_alert_amount", 1000)),
    }
    save_preferences(mobile, prefs)
    flash("Notification preferences saved.", "success")
    return redirect(url_for("sms.index", mobile=mobile))


# ── Unsubscribe / Reactivate ──────────────────────────────────────────────────

@bp.route("/unsubscribe", methods=["POST"])
def unsubscribe():
    mobile = request.form.get("mobile", "").strip()
    deactivate_sms_user(mobile)
    flash("You have unsubscribed from all SMS notifications.", "success")
    return redirect(url_for("sms.index", mobile=mobile))


@bp.route("/reactivate", methods=["POST"])
def reactivate():
    mobile = request.form.get("mobile", "").strip()
    reactivate_sms_user(mobile)
    flash("SMS notifications reactivated.", "success")
    return redirect(url_for("sms.index", mobile=mobile))


# ── Test SMS (manual trigger) ─────────────────────────────────────────────────

@bp.route("/test", methods=["POST"])
def test_sms():
    mobile = request.form.get("mobile", "").strip()
    user   = get_sms_user(mobile)

    if not user or not user["is_verified"]:
        flash("Mobile not verified.", "error")
        return redirect(url_for("sms.index"))

    from services.sms_service import send_sms
    from datetime import datetime
    result = send_sms(
        mobile,
        f"Expense Tracker Test SMS\nSent at {datetime.now().strftime('%d-%m-%Y %H:%M')}\n"
        "Your SMS notifications are working correctly!",
        alert_type="test",
        alert_key=None,   # no duplicate guard for manual test
    )
    if result["success"]:
        flash("Test SMS sent successfully!", "success")
    else:
        flash(f"Test SMS failed: {result['error']}", "error")
    return redirect(url_for("sms.index", mobile=mobile))
