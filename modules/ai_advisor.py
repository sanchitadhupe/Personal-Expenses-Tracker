"""
modules/ai_advisor.py  –  Blueprint for Module F.
Builds aggregated stats and calls the AI service for financial insights.
"""
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, flash
from database.queries import (
    get_kpi_summary, get_category_summary,
    get_essential_discretionary_summary, get_monthly_trend,
)
from services.watsonx_service import get_ai_advice
from utils.formatters import fmt_inr, month_label

bp = Blueprint("ai_advisor", __name__, url_prefix="/ai")

@bp.before_request
def require_login():
    if not session.get("user_email"):
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("auth.login"))


def _build_stats(date_from: str, date_to: str) -> dict:
    """Aggregate DB data into a compact stats dict for the AI prompt."""
    kpi      = get_kpi_summary(date_from=date_from, date_to=date_to)
    cat_rows = get_category_summary(date_from=date_from, date_to=date_to)
    ed_rows  = get_essential_discretionary_summary(date_from=date_from, date_to=date_to)
    trend    = get_monthly_trend(year=2025)

    # Highest-spend month
    monthly_totals: dict[str, float] = {}
    for r in trend:
        m = str(r["month"]).zfill(2)
        monthly_totals[m] = monthly_totals.get(m, 0) + r["total"]
    highest_month_key = max(monthly_totals, key=monthly_totals.get) if monthly_totals else "N/A"

    # Essential / Discretionary
    ess  = next((r["total"] for r in ed_rows if r["type"] == "Essential"),    0)
    disc = next((r["total"] for r in ed_rows if r["type"] == "Discretionary"), 0)

    return {
        "period":              f"{date_from} to {date_to}",
        "grand_total":         kpi["grand_total"],
        "daily_total":         kpi["daily_total"],
        "festival_total":      kpi["festival_total"],
        "total_count":         kpi["total_count"],
        "avg_amount":          kpi["avg_amount"],
        "highest_month":       month_label(highest_month_key),
        "highest_month_amt":   monthly_totals.get(highest_month_key, 0),
        "top_categories":      [{"category": r["category"], "total": r["total"]}
                                 for r in cat_rows[:5]],
        "essential_total":     ess,
        "discretionary_total": disc,
    }


def _safe_dates(date_from: str, date_to: str) -> tuple[str, str]:
    """
    Validate dates and fall back to full-year 2025 if:
      - either string is not a valid YYYY-MM-DD
      - the range is reversed
      - no transactions exist in the given range (future year, etc.)
    """
    import re
    from database.queries import get_db
    pat = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    if not pat.match(date_from) or not pat.match(date_to):
        return "2025-01-01", "2025-12-31"
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    # If the range returns zero transactions, default to full 2025
    try:
        db = get_db()
        row = db.execute(
            "SELECT COUNT(*) AS n FROM transactions WHERE date >= ? AND date <= ?",
            (date_from, date_to)
        ).fetchone()
        if row["n"] == 0:
            return "2025-01-01", "2025-12-31"
    except Exception:
        return "2025-01-01", "2025-12-31"
    return date_from, date_to


@bp.route("/")
def index():
    date_from, date_to = _safe_dates(
        request.args.get("date_from", "2025-01-01"),
        request.args.get("date_to",   "2025-12-31"),
    )
    stats = _build_stats(date_from, date_to)

    return render_template(
        "ai_advisor.html",
        stats=stats,
        advice=None,
        error=None,
        fmt_inr=fmt_inr,
        date_from=date_from,
        date_to=date_to,
        active_page="ai",
    )


@bp.route("/analyse", methods=["POST"])
def analyse():
    date_from, date_to = _safe_dates(
        request.form.get("date_from", "2025-01-01"),
        request.form.get("date_to",   "2025-12-31"),
    )
    stats  = _build_stats(date_from, date_to)
    result = get_ai_advice(stats)

    return render_template(
        "ai_advisor.html",
        stats=stats,
        advice=result.get("advice"),
        error=result.get("error"),
        fmt_inr=fmt_inr,
        date_from=date_from,
        date_to=date_to,
        active_page="ai",
    )
