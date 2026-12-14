"""
services/otp_service.py
Generate, send and verify OTPs — delivered via email.
"""
import random
import string
from datetime import datetime, timedelta
from database.db_manager import get_db
from services.sms_service import send_sms

OTP_EXPIRY_MINUTES = 10
OTP_LENGTH         = 6


def _generate_otp() -> str:
    """Return a 6-digit numeric OTP."""
    return "".join(random.choices(string.digits, k=OTP_LENGTH))


def create_and_send_otp(mobile: str, email: str = None) -> dict:
    """
    Generate a new OTP, store it, and send via email.
    Invalidates any previous unused OTPs for this number.

    Args:
        mobile: User's mobile number (used as identifier)
        email:  Recipient email address for OTP delivery

    Returns: {"success": bool, "error": str|None}
    """
    db  = get_db()
    otp = _generate_otp()
    expires_at = (datetime.utcnow() + timedelta(minutes=OTP_EXPIRY_MINUTES)).isoformat()

    # Invalidate old OTPs for this number
    db.execute(
        "UPDATE sms_otp SET is_used=1 WHERE mobile=? AND is_used=0",
        (mobile,)
    )
    db.execute(
        "INSERT INTO sms_otp (mobile, otp_code, expires_at) VALUES (?,?,?)",
        (mobile, otp, expires_at)
    )
    db.commit()

    # If no email passed, try to fetch it from sms_users
    if not email:
        row = db.execute(
            "SELECT email FROM sms_users WHERE mobile=?", (mobile,)
        ).fetchone()
        if row:
            email = row["email"]

    message = (
        f"Your Expense Tracker OTP is: {otp}\n"
        f"Valid for {OTP_EXPIRY_MINUTES} minutes. Do not share with anyone."
    )

    # Send via email
    return send_sms(mobile, message, alert_type="otp", recipient_email=email)


def verify_otp(mobile: str, otp_entered: str) -> dict:
    """
    Verify the OTP entered by the user.

    Returns:
        {"success": bool, "error": str|None}
    """
    db  = get_db()
    now = datetime.utcnow().isoformat()

    row = db.execute("""
        SELECT id, otp_code, expires_at, is_used
        FROM sms_otp
        WHERE mobile=? AND is_used=0
        ORDER BY created_at DESC
        LIMIT 1
    """, (mobile,)).fetchone()

    if not row:
        return {"success": False, "error": "No active OTP found. Please request a new one."}

    if row["is_used"]:
        return {"success": False, "error": "OTP already used. Please request a new one."}

    if now > row["expires_at"]:
        return {"success": False, "error": f"OTP expired. Please request a new one."}

    if row["otp_code"] != otp_entered.strip():
        return {"success": False, "error": "Incorrect OTP. Please try again."}

    # Mark OTP as used and verify the user
    db.execute("UPDATE sms_otp SET is_used=1 WHERE id=?", (row["id"],))
    db.execute("""
        UPDATE sms_users
        SET is_verified=1, verified_at=datetime('now')
        WHERE mobile=?
    """, (mobile,))
    db.commit()

    return {"success": True, "error": None}
