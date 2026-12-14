"""
modules/profile.py  –  User profile page (edit name & mobile).
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from database.db_manager import get_db

bp = Blueprint("profile", __name__, url_prefix="/profile")


@bp.before_request
def require_login():
    if not session.get("user_email"):
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("auth.login"))


def _normalise_mobile(mobile: str) -> str:
    if not mobile:
        return ""
    digits = "".join(c for c in mobile if c.isdigit())
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    return ""


@bp.route("/", methods=["GET", "POST"])
def index():
    email = session.get("user_email")
    db    = get_db()
    user  = db.execute("SELECT * FROM app_users WHERE email=?", (email,)).fetchone()

    if request.method == "POST":
        name   = request.form.get("name", "").strip()
        mobile = request.form.get("mobile", "").strip()

        if not name:
            flash("Name cannot be empty.", "error")
            return render_template("profile.html", user=user, active_page="profile")

        mobile_normalised = _normalise_mobile(mobile) or None

        db.execute(
            "UPDATE app_users SET name=?, mobile=? WHERE email=?",
            (name, mobile_normalised, email)
        )
        db.commit()
        flash("Profile updated successfully!", "success")
        # Refresh user object
        user = db.execute("SELECT * FROM app_users WHERE email=?", (email,)).fetchone()

    return render_template("profile.html", user=user, active_page="profile")
