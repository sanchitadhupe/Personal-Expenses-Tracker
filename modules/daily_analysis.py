"""
modules/daily_analysis.py  –  Blueprint for Module C.
Deep-dive analytics for Daily expense transactions.
Unique charts (not duplicated from dashboard):
  1. Daily Spending Trend (date-by-date line)
  2. Category-Wise Daily Spend (horizontal bar)
  3. Day-of-Week Heatmap (which day do you spend most?)
  4. Weekly Spend Comparison (bar per week)
  5. Top 7 Highest Single-Day Spends (horizontal bar)
"""
import json
from flask import Blueprint, render_template, request, session, redirect, url_for, flash
from database.queries import (
    get_category_summary, get_daily_trend, get_kpi_summary,
    get_day_of_week_summary, get_top_spending_days, get_weekly_trend,
)
from utils.formatters import fmt_inr, fmt_date

bp = Blueprint("daily", __name__, url_prefix="/daily")


@bp.before_request
def require_login():
    if not session.get("user_email"):
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("auth.login"))


COLORS_10 = ["#3b82d4","#7c5cd8","#22c55e","#f59e0b","#ef4444",
             "#06b6d4","#84cc16","#f97316","#ec4899","#6366f1"]

DOW_ORDER = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DOW_COLORS = ["#3b82d4","#3b82d4","#3b82d4","#3b82d4","#3b82d4","#f59e0b","#ef4444"]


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

    kpi        = get_kpi_summary(date_from=date_from, date_to=date_to)
    daily_rows = get_daily_trend(date_from=date_from, date_to=date_to)
    cat_rows   = get_category_summary("Daily", date_from, date_to)
    dow_rows   = get_day_of_week_summary(date_from, date_to)
    top_days   = get_top_spending_days(date_from, date_to, limit=7)
    week_rows  = get_weekly_trend(date_from, date_to)

    # ── Chart 1: Daily spending trend (date by date line) ────────────────
    trend_chart = {
        "data": [{
            "x": [r["date"] for r in daily_rows],
            "y": [r["total"] for r in daily_rows],
            "type": "scatter", "mode": "lines+markers",
            "marker": {"color": "#3b82d4", "size": 4},
            "line": {"color": "#3b82d4"},
            "name": "Daily Spend",
        }],
        "layout": {
            "title": "Daily Spending Trend",
            "xaxis": {"title": "Date"},
            "yaxis": {"title": "Amount (₹)"},
            "margin": {"t": 40, "b": 60},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
        },
    }

    # ── Chart 2: Category breakdown horizontal bar ───────────────────────
    top_cats = cat_rows[:12]
    cat_chart = {
        "data": [{
            "x": [r["total"] for r in top_cats],
            "y": [r["category"] for r in top_cats],
            "type": "bar", "orientation": "h",
            "marker": {"color": COLORS_10[:len(top_cats)]},
            "text": [fmt_inr(r["total"]) for r in top_cats],
            "textposition": "outside",
        }],
        "layout": {
            "title": "Category-Wise Daily Spend",
            "xaxis": {"title": "Amount (₹)"},
            "yaxis": {"autorange": "reversed"},
            "margin": {"t": 40, "l": 160, "b": 40},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
        },
    }

    # ── Chart 3: Day-of-week spending pattern ────────────────────────────
    # Reorder rows into Mon-Sun
    dow_map = {r["day_name"]: r["total"] for r in dow_rows}
    dow_totals = [dow_map.get(d, 0) for d in DOW_ORDER]
    dow_chart = {
        "data": [{
            "x": DOW_ORDER,
            "y": dow_totals,
            "type": "bar",
            "marker": {"color": DOW_COLORS},
            "text": [fmt_inr(v) for v in dow_totals],
            "textposition": "outside",
        }],
        "layout": {
            "title": "Spending by Day of Week",
            "xaxis": {"title": "Day"},
            "yaxis": {"title": "Total Spent (₹)"},
            "margin": {"t": 40, "b": 50},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
            "annotations": [{
                "x": 0.5, "y": -0.18, "xref": "paper", "yref": "paper",
                "text": "Yellow = Saturday  |  Red = Sunday",
                "showarrow": False, "font": {"size": 10, "color": "#888"},
            }],
        },
    }

    # ── Chart 4: Weekly spend comparison (bar per week) ──────────────────
    week_chart = {
        "data": [{
            "x": [r["week_label"] for r in week_rows],
            "y": [r["total"] for r in week_rows],
            "type": "bar",
            "marker": {"color": "#7c5cd8"},
            "text": [fmt_inr(r["total"]) for r in week_rows],
            "textposition": "outside",
        }],
        "layout": {
            "title": "Weekly Spend Comparison",
            "xaxis": {"title": "Week", "tickangle": -35},
            "yaxis": {"title": "Total (₹)"},
            "margin": {"t": 40, "b": 80},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
        },
    }

    # ── Chart 5: Top 7 highest single-day spends ─────────────────────────
    top_days_chart = {
        "data": [{
            "x": [r["total"] for r in top_days],
            "y": [r["date"] for r in top_days],
            "type": "bar", "orientation": "h",
            "marker": {"color": "#ef4444"},
            "text": [fmt_inr(r["total"]) for r in top_days],
            "textposition": "outside",
        }],
        "layout": {
            "title": "Top 7 Highest Spending Days",
            "xaxis": {"title": "Amount (₹)"},
            "yaxis": {"autorange": "reversed"},
            "margin": {"t": 40, "l": 110, "b": 40},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
        },
    }

    charts = {
        "trend":     json.dumps(trend_chart),
        "category":  json.dumps(cat_chart),
        "dow":       json.dumps(dow_chart),
        "weekly":    json.dumps(week_chart),
        "top_days":  json.dumps(top_days_chart),
    }

    return render_template(
        "daily_analysis.html",
        kpi=kpi,
        charts=charts,
        cat_rows=cat_rows,
        top_days=top_days,
        fmt_inr=fmt_inr,
        fmt_date=fmt_date,
        date_from=date_from,
        date_to=date_to,
        active_page="daily",
    )
