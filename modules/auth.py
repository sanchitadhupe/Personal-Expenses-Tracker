"""
modules/auth.py
User registration, login and logout via email OTP.

Flow:
  Register: name + email + mobile → OTP sent (email + SMS) → verify → logged in
  Login:    email + mobile → OTP sent (email + SMS) → verify → logged in
  Logout:   clears session

Session key: session["user_email"]
"""
import os
import random
import string
from datetime import datetime, timedelta
from functools import wraps
from flask import (
    Blueprint, render_template, request, redirect,
    url_for, flash, session, g
)
from database.db_manager import get_db
from services.sms_service import send_sms

bp = Blueprint("auth", __name__, url_prefix="/auth")

OTP_EXPIRY_MINUTES = 10


# ── Helpers ───────────────────────────────────────────────────────────────────

def _generate_otp() -> str:
    return "".join(random.choices(string.digits, k=6))


def _normalise_mobile(mobile: str) -> str:
    """
    Normalise mobile number to E.164 format (+91XXXXXXXXXX for Indian numbers).
    Returns empty string if invalid/empty.
    """
    if not mobile:
        return ""
    # Strip all spaces, dashes, parentheses
    digits = "".join(c for c in mobile if c.isdigit() or c == "+")
    digits = digits.replace("+", "")
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    if len(digits) == 13 and mobile.startswith("+"):
        return f"+{digits}"
    return ""  # unrecognised format — ignore


def _send_otp(email: str) -> dict:
    """Generate OTP, store it, send via email. Returns {"success", "error"}."""
    db  = get_db()
    otp = _generate_otp()
    expires_at = (datetime.utcnow() + timedelta(minutes=OTP_EXPIRY_MINUTES)).isoformat()

    # Invalidate previous OTPs for this email
    db.execute("UPDATE app_otp SET is_used=1 WHERE email=? AND is_used=0", (email,))
    db.execute(
        "INSERT INTO app_otp (email, otp_code, expires_at) VALUES (?,?,?)",
        (email, otp, expires_at)
    )
    db.commit()

    message = (
        f"Your Expense Tracker OTP is: {otp}\n"
        f"Valid for {OTP_EXPIRY_MINUTES} minutes. Do not share with anyone."
    )
    return send_sms(email, message, alert_type="auth_otp", recipient_email=email)


def _verify_otp(email: str, otp_entered: str) -> dict:
    """Verify OTP. Returns {"success": bool, "error": str|None}."""
    db  = get_db()
    now = datetime.utcnow().isoformat()

    row = db.execute("""
        SELECT id, otp_code, expires_at, is_used
        FROM app_otp
        WHERE email=? AND is_used=0
        ORDER BY created_at DESC LIMIT 1
    """, (email,)).fetchone()

    if not row:
        return {"success": False, "error": "No active OTP found. Please request a new one."}
    if now > row["expires_at"]:
        return {"success": False, "error": "OTP expired. Please request a new one."}
    if row["otp_code"] != otp_entered.strip():
        return {"success": False, "error": "Incorrect OTP. Please try again."}

    db.execute("UPDATE app_otp SET is_used=1 WHERE id=?", (row["id"],))
    db.commit()
    return {"success": True, "error": None}


def login_required(f):
    """Decorator — redirects to login if user not in session."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_email"):
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login"))
        return f(*args, **kwargs)
    return decorated


def get_current_user():
    """Return the logged-in user row or None."""
    email = session.get("user_email")
    if not email:
        return None
    return get_db().execute(
        "SELECT * FROM app_users WHERE email=?", (email,)
    ).fetchone()


# ── Register ──────────────────────────────────────────────────────────────────

@bp.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_email"):
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        name   = request.form.get("name", "").strip()
        email  = request.form.get("email", "").strip().lower()
        mobile = request.form.get("mobile", "").strip()

        if not name or not email:
            flash("Name and email are required.", "error")
            return render_template("auth/register.html")

        # Normalise mobile: strip spaces/dashes, ensure +91 prefix if 10 digits
        mobile = _normalise_mobile(mobile)

        db   = get_db()
        user = db.execute("SELECT * FROM app_users WHERE email=?", (email,)).fetchone()

        if user and user["is_verified"]:
            flash("Email already registered. Please log in.", "info")
            return redirect(url_for("auth.login"))

        # Create/update user record (include mobile)
        if user:
            db.execute(
                "UPDATE app_users SET name=?, mobile=? WHERE email=?",
                (name, mobile or None, email)
            )
        else:
            db.execute(
                "INSERT INTO app_users (name, email, mobile) VALUES (?,?,?)",
                (name, email, mobile or None)
            )
        db.commit()

        result = _send_otp(email)
        if result["success"]:
            session["pending_auth_email"] = email
            flash(f"OTP sent to {email}. Enter it below to complete registration.", "success")
            return redirect(url_for("auth.verify_otp_page", mode="register"))
        else:
            flash(f"Could not send OTP: {result['error']}", "error")

    return render_template("auth/register.html")


# ── Login ─────────────────────────────────────────────────────────────────────

@bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_email"):
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        email  = request.form.get("email", "").strip().lower()
        mobile = request.form.get("mobile", "").strip()

        if not email:
            flash("Email is required.", "error")
            return render_template("auth/login.html")

        mobile = _normalise_mobile(mobile)

        db   = get_db()
        user = db.execute("SELECT * FROM app_users WHERE email=?", (email,)).fetchone()

        if not user:
            flash("Email not registered. Please register first.", "error")
            return redirect(url_for("auth.register"))

        # Update mobile if user provided one
        if mobile:
            db.execute(
                "UPDATE app_users SET mobile=? WHERE email=?",
                (mobile, email)
            )
            db.commit()

        result = _send_otp(email)
        if result["success"]:
            session["pending_auth_email"] = email
            flash(f"OTP sent to {email}. Enter it below to log in.", "success")
            return redirect(url_for("auth.verify_otp_page", mode="login"))
        else:
            flash(f"Could not send OTP: {result['error']}", "error")

    return render_template("auth/login.html")


# ── OTP Verify ────────────────────────────────────────────────────────────────

@bp.route("/verify", methods=["GET", "POST"])
def verify_otp_page():
    mode  = request.args.get("mode", "login")
    email = session.get("pending_auth_email", "")

    if not email:
        flash("Session expired. Please start again.", "warning")
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        otp   = request.form.get("otp", "").strip()
        mode  = request.form.get("mode", "login")
        result = _verify_otp(email, otp)

        if result["success"]:
            # Mark user as verified and log them in
            db = get_db()
            db.execute("UPDATE app_users SET is_verified=1 WHERE email=?", (email,))
            db.commit()
            session.pop("pending_auth_email", None)
            session["user_email"] = email
            flash(f"Welcome! You are now logged in as {email}.", "success")
            return redirect(url_for("dashboard.index"))
        else:
            flash(result["error"], "error")

    return render_template("auth/verify.html", email=email, mode=mode)


@bp.route("/resend", methods=["POST"])
def resend_otp():
    email = session.get("pending_auth_email", "")
    mode  = request.form.get("mode", "login")
    if not email:
        flash("Session expired. Please start again.", "warning")
        return redirect(url_for("auth.login"))
    result = _send_otp(email)
    if result["success"]:
        flash(f"New OTP sent to {email}.", "success")
    else:
        flash(f"Could not send OTP: {result['error']}", "error")
    return redirect(url_for("auth.verify_otp_page", mode=mode))


# ── Logout ────────────────────────────────────────────────────────────────────

@bp.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
