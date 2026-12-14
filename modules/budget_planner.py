"""
modules/budget_planner.py  –  Blueprint for Module E.
Create/manage monthly and festival budgets; compare vs actual.
"""
import json
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from database.queries import (
    upsert_monthly_budget, upsert_festival_budget, upsert_category_budget,
    get_all_monthly_budgets, get_all_festival_budgets, get_category_budgets,
    get_monthly_budget, get_festival_budget, delete_monthly_budget,
    delete_festival_budget, get_kpi_summary, get_category_summary,
    get_unique_festivals, get_unique_categories, get_db,
)
from utils.validators import validate_budget_form
from utils.formatters import fmt_inr

bp = Blueprint("budget", __name__, url_prefix="/budget")

@bp.before_request
def require_login():
    if not session.get("user_email"):
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("auth.login"))

MONTH_NAMES = [
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def _get_actual_monthly(year: int, month: int) -> float:
    db = get_db()
    row = db.execute("""
        SELECT COALESCE(SUM(amount_inr),0) AS total
        FROM transactions
        WHERE strftime('%Y', date)=? AND strftime('%m', date)=?
    """, (str(year), str(month).zfill(2))).fetchone()
    return row["total"] if row else 0.0


def _get_actual_festival(festival_name: str, year: int) -> float:
    db = get_db()
    row = db.execute("""
        SELECT COALESCE(SUM(amount_inr),0) AS total
        FROM transactions
        WHERE festival=? AND strftime('%Y', date)=?
    """, (festival_name, str(year))).fetchone()
    return row["total"] if row else 0.0


@bp.route("/")
def index():
    year = int(request.args.get("year", 2025))

    # Monthly budgets with actuals
    monthly_budgets = get_all_monthly_budgets()
    monthly_data = []
    for b in monthly_budgets:
        if b["year"] != year:
            continue
        actual = _get_actual_monthly(b["year"], b["month"])
        remaining = b["total_budget"] - actual
        monthly_data.append({
            "year":          b["year"],
            "month":         b["month"],
            "month_name":    MONTH_NAMES[b["month"]],
            "budget":        b["total_budget"],
            "actual":        actual,
            "remaining":     remaining,
            "overspent":     remaining < 0,
            "pct_used":      min(round(actual / b["total_budget"] * 100, 1), 999) if b["total_budget"] else 0,
        })

    # Festival budgets with actuals
    festival_budgets = get_all_festival_budgets()
    festival_data = []
    for b in festival_budgets:
        if b["year"] != year:
            continue
        actual = _get_actual_festival(b["festival_name"], b["year"])
        remaining = b["total_budget"] - actual
        festival_data.append({
            "festival":  b["festival_name"],
            "budget":    b["total_budget"],
            "actual":    actual,
            "remaining": remaining,
            "overspent": remaining < 0,
            "pct_used":  min(round(actual / b["total_budget"] * 100, 1), 999) if b["total_budget"] else 0,
        })

    # Budget vs Actual chart (monthly)
    if monthly_data:
        bva_chart = {
            "data": [
                {
                    "x": [d["month_name"] for d in monthly_data],
                    "y": [d["budget"] for d in monthly_data],
                    "name": "Budget", "type": "bar",
                    "marker": {"color": "#3b82d4"},
                },
                {
                    "x": [d["month_name"] for d in monthly_data],
                    "y": [d["actual"] for d in monthly_data],
                    "name": "Actual", "type": "bar",
                    "marker": {"color": [
                        "#ef4444" if d["overspent"] else "#22c55e"
                        for d in monthly_data
                    ]},
                },
            ],
            "layout": {
                "barmode": "group", "title": f"Budget vs Actual – {year}",
                "xaxis": {"title": "Month"},
                "yaxis": {"title": "Amount (₹)"},
                "margin": {"t": 40, "b": 60},
                "plot_bgcolor": "#f7f8fa", "paper_bgcolor": "#ffffff",
            },
        }
    else:
        bva_chart = None

    return render_template(
        "budget_planner.html",
        monthly_data=monthly_data,
        festival_data=festival_data,
        bva_chart=json.dumps(bva_chart) if bva_chart else None,
        year=year,
        fmt_inr=fmt_inr,
        month_names=MONTH_NAMES,
        festivals=get_unique_festivals(),
        active_page="budget",
    )


@bp.route("/monthly/add", methods=["POST"])
def add_monthly_budget():
    form = request.form
    errors = validate_budget_form({"budget_amt": form.get("total_budget")})
    if errors:
        flash(" | ".join(errors), "error")
    else:
        upsert_monthly_budget(
            int(form["year"]), int(form["month"]),
            float(form["total_budget"]), form.get("notes", "")
        )
        flash(f"Budget set for {MONTH_NAMES[int(form['month'])]} {form['year']}.", "success")
    return redirect(url_for("budget.index", year=form.get("year", 2025)))


@bp.route("/monthly/delete", methods=["POST"])
def delete_monthly():
    delete_monthly_budget(int(request.form["year"]), int(request.form["month"]))
    flash("Monthly budget deleted.", "success")
    return redirect(url_for("budget.index", year=request.form.get("year", 2025)))


@bp.route("/festival/add", methods=["POST"])
def add_festival_budget():
    form = request.form
    errors = validate_budget_form({"budget_amt": form.get("total_budget")})
    if errors:
        flash(" | ".join(errors), "error")
    else:
        upsert_festival_budget(
            form["festival_name"], int(form["year"]),
            float(form["total_budget"]), form.get("notes", "")
        )
        flash(f"Festival budget set for {form['festival_name']}.", "success")
    return redirect(url_for("budget.index", year=form.get("year", 2025)))


@bp.route("/festival/delete", methods=["POST"])
def delete_festival():
    delete_festival_budget(request.form["festival_name"], int(request.form["year"]))
    flash("Festival budget deleted.", "success")
    return redirect(url_for("budget.index", year=request.form.get("year", 2025)))
