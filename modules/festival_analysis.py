"""
modules/festival_analysis.py  –  Blueprint for Module D.
Analytics for Festival expense transactions.
"""
import json
from flask import Blueprint, render_template, request, session, redirect, url_for, flash
from database.queries import (
    get_festival_summary, get_category_summary, get_kpi_summary,
    get_unique_festivals, get_all_transactions,
)
from utils.formatters import fmt_inr, fmt_date

bp = Blueprint("festival", __name__, url_prefix="/festival")

@bp.before_request
def require_login():
    if not session.get("user_email"):
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("auth.login"))

COLORS_12 = ["#7c5cd8","#3b82d4","#f59e0b","#22c55e","#ef4444",
             "#06b6d4","#f97316","#ec4899","#6366f1","#84cc16","#a78bfa","#fb923c"]


@bp.route("/")
def index():
    selected_festival = request.args.get("festival", "All")
    festivals = ["All"] + get_unique_festivals()

    # Festival-only KPI
    all_fest_txns = get_all_transactions({"expense_type": "Festival"})
    grand_total   = sum(r["amount_inr"] for r in all_fest_txns)
    txn_count     = len(all_fest_txns)

    # Festival summary table
    fest_summary  = get_festival_summary()

    # Category breakdown for festivals
    cat_rows = get_category_summary("Festival")

    # Category chart
    top_cats = cat_rows[:15]
    cat_chart = {
        "data": [{
            "x": [r["total"] for r in top_cats],
            "y": [r["category"] for r in top_cats],
            "type": "bar", "orientation": "h",
            "marker": {"color": COLORS_12[:len(top_cats)]},
            "text": [fmt_inr(r["total"]) for r in top_cats],
            "textposition": "outside",
        }],
        "layout": {
            "title": "Festival Category-Wise Spend",
            "xaxis": {"title": "Amount (₹)"},
            "yaxis": {"autorange": "reversed"},
            "margin": {"t": 40, "l": 180, "b": 40},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
        },
    }

    # Festival comparison bar chart
    fest_chart = {
        "data": [{
            "x": [r["festival"] for r in fest_summary],
            "y": [r["total"] for r in fest_summary],
            "type": "bar",
            "marker": {"color": COLORS_12[:len(fest_summary)]},
            "text": [fmt_inr(r["total"]) for r in fest_summary],
            "textposition": "outside",
        }],
        "layout": {
            "title": "Festival-Wise Total Spend",
            "xaxis": {"title": "Festival", "tickangle": -30},
            "yaxis": {"title": "Amount (₹)"},
            "margin": {"t": 40, "b": 100},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
        },
    }

    # Festival share pie
    pie_chart = {
        "data": [{
            "labels": [r["festival"] for r in fest_summary],
            "values": [r["total"] for r in fest_summary],
            "type": "pie", "hole": 0.4,
            "marker": {"colors": COLORS_12},
            "textinfo": "label+percent",
        }],
        "layout": {
            "title": "Festival Spend Share",
            "margin": {"t": 40, "b": 20},
            "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
        },
    }

    charts = {
        "category": json.dumps(cat_chart),
        "festival": json.dumps(fest_chart),
        "pie":      json.dumps(pie_chart),
    }

    return render_template(
        "festival_analysis.html",
        grand_total=grand_total,
        txn_count=txn_count,
        fest_summary=fest_summary,
        charts=charts,
        festivals=festivals,
        selected_festival=selected_festival,
        fmt_inr=fmt_inr,
        fmt_date=fmt_date,
        active_page="festival",
    )
