"""
modules/spending_goals.py  –  Monthly spending goal alerts.
Users set a monthly spend goal; the page shows % used with alerts.
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from database.db_manager import get_db
from database.queries import get_kpi_summary
from utils.formatters import fmt_inr
from datetime import datetime

bp = Blueprint("goals", __name__, url_prefix="/goals")


@bp.before_request
def require_login():
    if not session.get("user_email"):
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("auth.login"))


def _get_goals():
    db = get_db()
    return db.execute(
        "SELECT * FROM spending_goals ORDER BY year DESC, month DESC"
    ).fetchall()


def _get_goal(year: int, month: int):
    db = get_db()
    return db.execute(
        "SELECT * FROM spending_goals WHERE year=? AND month=?", (year, month)
    ).fetchone()


def _upsert_goal(year: int, month: int, goal_amount: float):
    db = get_db()
    db.execute("""
        INSERT INTO spending_goals (year, month, goal_amount)
        VALUES (?,?,?)
        ON CONFLICT(year, month) DO UPDATE SET goal_amount=excluded.goal_amount,
                                               updated_at=datetime('now')
    """, (year, month, goal_amount))
    db.commit()


def _delete_goal(year: int, month: int):
    db = get_db()
    db.execute("DELETE FROM spending_goals WHERE year=? AND month=?", (year, month))
    db.commit()


def _build_goal_status(goals):
    """For each goal, fetch actual spend and compute % used + alert level."""
    result = []
    for g in goals:
        date_from = f"{g['year']}-{g['month']:02d}-01"
        # Last day of month
        import calendar
        last_day = calendar.monthrange(g['year'], g['month'])[1]
        date_to  = f"{g['year']}-{g['month']:02d}-{last_day:02d}"

        kpi    = get_kpi_summary(date_from=date_from, date_to=date_to)
        spent  = kpi["grand_total"]
        goal   = g["goal_amount"]
        pct    = round((spent / goal * 100), 1) if goal > 0 else 0
        remaining = max(goal - spent, 0)

        if pct >= 100:
            alert = "exceeded"   # red
        elif pct >= 80:
            alert = "warning"    # orange
        elif pct >= 50:
            alert = "halfway"    # yellow
        else:
            alert = "safe"       # green

        result.append({
            "year":        g["year"],
            "month":       g["month"],
            "month_label": datetime(g["year"], g["month"], 1).strftime("%B %Y"),
            "goal":        goal,
            "spent":       spent,
            "remaining":   remaining,
            "pct":         min(pct, 100),
            "pct_raw":     pct,
            "alert":       alert,
        })
    return result


@bp.route("/", methods=["GET", "POST"])
def index():
    now = datetime.now()

    if request.method == "POST":
        action = request.form.get("action", "save")

        if action == "delete":
            year  = int(request.form.get("year",  now.year))
            month = int(request.form.get("month", now.month))
            _delete_goal(year, month)
            flash(f"Goal for {datetime(year, month, 1).strftime('%B %Y')} deleted.", "info")
            return redirect(url_for("goals.index"))

        # Save
        try:
            year   = int(request.form.get("year",  now.year))
            month  = int(request.form.get("month", now.month))
            amount = float(request.form.get("goal_amount", 0))
            if amount <= 0:
                raise ValueError("Goal must be positive")
        except (ValueError, TypeError):
            flash("Please enter a valid goal amount.", "error")
            return redirect(url_for("goals.index"))

        _upsert_goal(year, month, amount)
        flash(f"Goal set for {datetime(year, month, 1).strftime('%B %Y')}: {fmt_inr(amount)}", "success")
        return redirect(url_for("goals.index"))

    goals       = _get_goals()
    goal_status = _build_goal_status(goals)
    months      = [(i, datetime(2000, i, 1).strftime("%B")) for i in range(1, 13)]
    years       = list(range(2024, now.year + 2))

    return render_template(
        "spending_goals.html",
        goal_status=goal_status,
        months=months,
        years=years,
        current_year=now.year,
        current_month=now.month,
        fmt_inr=fmt_inr,
        active_page="goals",
    )
