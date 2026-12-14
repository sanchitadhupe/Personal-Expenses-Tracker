"""
modules/dashboard.py  –  Blueprint for the main dashboard (Module A).
"""
import json
from flask import Blueprint, render_template, request, session, redirect, url_for, flash
from database.queries import (
    get_kpi_summary, get_monthly_trend, get_category_summary,
    get_payment_mode_summary, get_essential_discretionary_summary,
)
from utils.formatters import fmt_inr, month_label

bp = Blueprint("dashboard", __name__)

@bp.before_request
def require_login():
    if not session.get("user_email"):
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("auth.login"))

CHART_COLORS = {
    "Daily":    "#3b82d4",
    "Festival": "#7c5cd8",
    "primary":  "#3b82d4",
}


def _build_charts(date_from, date_to):
    """Build all Plotly chart JSON objects for the dashboard."""
    # ── 1. Monthly trend ────────────────────────────────────────────────────
    trend_rows = get_monthly_trend(year=2025)
    daily_monthly   = {str(r["month"]): 0 for r in range(1, 13)} if not trend_rows else {}
    festival_monthly = {}
    for r in trend_rows:
        m = str(r["month"]).zfill(2)
        if r["expense_type"] == "Daily":
            daily_monthly[m]    = round(r["total"], 2)
        else:
            festival_monthly[m] = round(r["total"], 2)

    months = [str(i).zfill(2) for i in range(1, 13)]
    trend_chart = {
        "data": [
            {
                "x": [month_label(m) for m in months],
                "y": [daily_monthly.get(m, 0) for m in months],
                "name": "Daily", "type": "bar",
                "marker": {"color": CHART_COLORS["Daily"]},
            },
            {
                "x": [month_label(m) for m in months],
                "y": [festival_monthly.get(m, 0) for m in months],
                "name": "Festival", "type": "bar",
                "marker": {"color": CHART_COLORS["Festival"]},
            },
        ],
        "layout": {
            "barmode": "stack", "title": "Monthly Expense Trend",
            "xaxis": {"title": "Month"}, "yaxis": {"title": "Amount (₹)"},
            "legend": {"orientation": "h"},
            "margin": {"t": 40, "b": 40},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
        },
    }

    # ── 2. Category-wise spending ────────────────────────────────────────────
    cat_rows = get_category_summary(date_from=date_from, date_to=date_to)
    top_cats = cat_rows[:10]
    cat_chart = {
        "data": [{
            "x": [r["total"] for r in top_cats],
            "y": [r["category"] for r in top_cats],
            "type": "bar", "orientation": "h",
            "marker": {"color": CHART_COLORS["primary"]},
            "text": [fmt_inr(r["total"]) for r in top_cats],
            "textposition": "outside",
        }],
        "layout": {
            "title": "Top 10 Categories by Spend",
            "xaxis": {"title": "Amount (₹)"}, "yaxis": {"autorange": "reversed"},
            "margin": {"t": 40, "l": 160, "b": 40},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
        },
    }

    # ── 3. Daily vs Festival pie ─────────────────────────────────────────────
    kpi = get_kpi_summary(date_from=date_from, date_to=date_to)
    dvf_chart = {
        "data": [{
            "labels": ["Daily", "Festival"],
            "values": [kpi["daily_total"], kpi["festival_total"]],
            "type": "pie",
            "marker": {"colors": [CHART_COLORS["Daily"], CHART_COLORS["Festival"]]},
            "textinfo": "label+percent",
            "hole": 0.4,
        }],
        "layout": {
            "title": "Daily vs Festival Spend",
            "margin": {"t": 40, "b": 20},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
        },
    }

    # ── 4. Payment mode donut ─────────────────────────────────────────────────
    pm_rows = get_payment_mode_summary(date_from=date_from, date_to=date_to)
    pm_chart = {
        "data": [{
            "labels": [r["payment_mode"] for r in pm_rows],
            "values": [r["total"] for r in pm_rows],
            "type": "pie", "hole": 0.4,
            "marker": {"colors": ["#3b82d4","#7c5cd8","#22c55e","#f59e0b"]},
            "textinfo": "label+percent",
        }],
        "layout": {
            "title": "Payment Mode Distribution",
            "margin": {"t": 40, "b": 20},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
        },
    }

    # ── 5. Essential vs Discretionary ────────────────────────────────────────
    ed_rows = get_essential_discretionary_summary(date_from=date_from, date_to=date_to)
    ed_chart = {
        "data": [{
            "labels": [r["type"] for r in ed_rows],
            "values": [r["total"] for r in ed_rows],
            "type": "pie", "hole": 0.4,
            "marker": {"colors": ["#22c55e", "#f59e0b"]},
            "textinfo": "label+percent",
        }],
        "layout": {
            "title": "Essential vs Discretionary",
            "margin": {"t": 40, "b": 20},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
        },
    }

    return {
        "trend":   json.dumps(trend_chart),
        "category": json.dumps(cat_chart),
        "dvf":     json.dumps(dvf_chart),
        "payment": json.dumps(pm_chart),
        "essdisc": json.dumps(ed_chart),
    }


def _safe_dates(df: str, dt: str) -> tuple[str, str]:
    import re
    from database.queries import get_db
    pat = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    if not pat.match(df) or not pat.match(dt):
        return "2025-01-01", "2025-12-31"
    if df > dt:
        df, dt = dt, df
    try:
        db  = get_db()
        row = db.execute(
            "SELECT COUNT(*) AS n FROM transactions WHERE date >= ? AND date <= ?",
            (df, dt)
        ).fetchone()
        if row["n"] == 0:
            return "2025-01-01", "2025-12-31"
    except Exception:
        return "2025-01-01", "2025-12-31"
    return df, dt


@bp.route("/")
def index():
    date_from, date_to = _safe_dates(
        request.args.get("date_from", "2025-01-01"),
        request.args.get("date_to",   "2025-12-31"),
    )

    kpi    = get_kpi_summary(date_from=date_from, date_to=date_to)
    charts = _build_charts(date_from, date_to)

    return render_template(
        "dashboard.html",
        kpi=kpi,
        charts=charts,
        fmt_inr=fmt_inr,
        date_from=date_from,
        date_to=date_to,
        active_page="dashboard",
    )
