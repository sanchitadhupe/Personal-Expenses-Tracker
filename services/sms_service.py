"""
services/sms_service.py
OTP delivery via Gmail SMTP (email) + MSG91 (mobile SMS).

Credentials come from .env:
    MAIL_EMAIL      – your Gmail sender address
    MAIL_PASSWORD   – Gmail App Password (16-char, no spaces)
    MSG91_AUTH_KEY  – MSG91 API auth key (optional, enables SMS OTP)

Every send is logged to sms_log with a unique alert_key
so the same alert is NEVER sent twice for the same event.
"""
import os
import smtplib
import requests as http
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dotenv import load_dotenv

load_dotenv(override=True)


def _get_mail_cfg() -> dict:
    """Read Gmail credentials fresh from .env on every call."""
    return {
        "email":    os.getenv("MAIL_EMAIL", ""),
        "password": os.getenv("MAIL_PASSWORD", ""),
    }


def _credentials_ok() -> bool:
    cfg = _get_mail_cfg()
    return bool(cfg["email"] and cfg["password"])


def _send_sms_otp(mobile: str, otp: str) -> dict:
    """
    Send OTP to mobile via MSG91 API.
    mobile must be in E.164 without '+', e.g. '919322289724'.

    Returns: {"success": bool, "error": str|None}
    """
    auth_key = os.getenv("MSG91_AUTH_KEY", "")
    if not auth_key:
        return {"success": False, "error": "MSG91_AUTH_KEY not set in .env"}

    # Strip leading + for MSG91
    mobile_num = mobile.lstrip("+")
    try:
        resp = http.post(
            "https://api.msg91.com/api/v5/otp",
            json={"mobile": mobile_num, "otp": otp, "otp_expiry": 10},
            headers={"authkey": auth_key, "Content-Type": "application/json"},
            timeout=15,
        )
        data = resp.json()
        if data.get("type") == "success":
            return {"success": True, "error": None}
        return {"success": False, "error": data.get("message", str(data))}
    except Exception as exc:
        return {"success": False, "error": str(exc)[:200]}


def _already_sent(mobile: str, alert_key: str) -> bool:
    """Return True if this exact alert was already sent (duplicate guard)."""
    from database.db_manager import get_db
    row = get_db().execute(
        "SELECT 1 FROM sms_log WHERE mobile=? AND alert_key=? AND status='sent'",
        (mobile, alert_key)
    ).fetchone()
    return row is not None


def _log_sms(mobile: str, alert_type: str, alert_key: str,
             message: str, status: str, error_msg: str = None):
    """Write delivery result to sms_log. UNIQUE(mobile, alert_key) prevents dupes."""
    from database.db_manager import get_db
    db = get_db()
    try:
        db.execute("""
            INSERT OR IGNORE INTO sms_log
                (mobile, alert_type, alert_key, message, status, error_msg)
            VALUES (?,?,?,?,?,?)
        """, (mobile, alert_type, alert_key, message, status, error_msg))
        db.commit()
    except Exception:
        pass  # logging failure must never crash the app


def send_sms(mobile: str, message: str,
             alert_type: str = "general",
             alert_key: str = None,
             recipient_email: str = None) -> dict:
    """
    Send a notification email via Gmail SMTP.

    Args:
        mobile:          Recipient mobile (used as identifier/log key)
        message:         Message body to send
        alert_type:      Category label stored in log
        alert_key:       Unique event key — same key is never sent twice.
                         If None, no duplicate check is performed.
        recipient_email: Email address to deliver to. If None, falls back to
                         MAIL_EMAIL (sends to self — useful for testing).

    Returns:
        {"success": bool, "sid": None, "error": str|None}
    """
    if not _credentials_ok():
        return {
            "success": False, "sid": None,
            "error": "Email credentials not configured. Add MAIL_EMAIL and "
                     "MAIL_PASSWORD (Gmail App Password) to your .env file.",
        }

    # Duplicate guard
    if alert_key and _already_sent(mobile, alert_key):
        return {"success": True, "sid": None, "error": None, "duplicate": True}

    cfg  = _get_mail_cfg()
    to   = recipient_email or cfg["email"]  # fallback: send to self

    # Build email
    is_otp = alert_type == "otp"
    msg = MIMEMultipart("alternative")
    msg["Subject"] = "Your OTP – Expense Tracker" if is_otp else "Expense Tracker Notification"
    msg["From"]    = cfg["email"]
    msg["To"]      = to
    msg.attach(MIMEText(message, "plain"))

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(cfg["email"], cfg["password"])
            server.sendmail(cfg["email"], to, msg.as_string())

        if alert_key:
            _log_sms(mobile, alert_type, alert_key, message, "sent")
        return {"success": True, "sid": None, "error": None}

    except smtplib.SMTPAuthenticationError:
        err = "Gmail authentication failed. Check MAIL_EMAIL and MAIL_PASSWORD in .env."
        if alert_key:
            _log_sms(mobile, alert_type, alert_key, message, "failed", err)
        return {"success": False, "sid": None, "error": err}

    except Exception as exc:
        err = str(exc)[:200]
        if alert_key:
            _log_sms(mobile, alert_type, alert_key, message, "failed", err)
        return {"success": False, "sid": None, "error": err}
