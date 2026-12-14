"""
modules/predictions.py  –  AI-powered spending predictions.
Predicts next month's spending based on historical trends.
"""
from flask import Blueprint, render_template, request, session, redirect, url_for, flash
from database.queries import get_monthly_trend, get_category_summary, get_kpi_summary
from services.watsonx_service import get_ai_advice
from utils.formatters import fmt_inr, month_label
from datetime import datetime

bp = Blueprint("predictions", __name__, url_prefix="/predictions")


@bp.before_request
def require_login():
    if not session.get("user_email"):
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("auth.login"))


def _build_prediction_stats() -> dict:
    """Build stats for prediction prompt — uses all 2025 data."""
    trend    = get_monthly_trend(year=2025)
    cat_rows = get_category_summary(date_from="2025-01-01", date_to="2025-12-31")
    kpi      = get_kpi_summary(date_from="2025-01-01", date_to="2025-12-31")

    # Monthly totals for trend analysis
    monthly = {}
    for r in trend:
        m = int(r["month"])
        monthly[m] = monthly.get(m, 0) + r["total"]

    # Sort months with data
    months_with_data = sorted(monthly.keys())
    monthly_values   = [monthly[m] for m in months_with_data]

    avg_monthly = round(sum(monthly_values) / len(monthly_values), 2) if monthly_values else 0
    max_month   = max(monthly, key=monthly.get) if monthly else None
    min_month   = min(monthly, key=monthly.get) if monthly else None

    # Last 3 months trend
    last3 = months_with_data[-3:] if len(months_with_data) >= 3 else months_with_data
    last3_avg = round(sum(monthly[m] for m in last3) / len(last3), 2) if last3 else 0

    next_month_num  = datetime.now().month % 12 + 1
    next_month_name = datetime(2025, next_month_num, 1).strftime("%B")

    return {
        "period":          "January 2025 – December 2025",
        "grand_total":     kpi["grand_total"],
        "daily_total":     kpi["daily_total"],
        "festival_total":  kpi["festival_total"],
        "total_count":     kpi["total_count"],
        "avg_amount":      kpi["avg_amount"],
        "avg_monthly":     avg_monthly,
        "last3_avg":       last3_avg,
        "highest_month":   month_label(str(max_month).zfill(2)) if max_month else "N/A",
        "highest_month_amt": monthly.get(max_month, 0),
        "lowest_month":    month_label(str(min_month).zfill(2)) if min_month else "N/A",
        "lowest_month_amt": monthly.get(min_month, 0),
        "monthly_data":    {month_label(str(m).zfill(2)): monthly[m] for m in months_with_data},
        "top_categories":  [{"category": r["category"], "total": r["total"]} for r in cat_rows[:5]],
        "next_month":      next_month_name,
        "essential_total": kpi["grand_total"],
        "discretionary_total": 0,
        # Override period for prompt
        "is_prediction":   True,
    }


def _build_prediction_prompt(stats: dict) -> str:
    """Build prediction-specific prompt."""
    monthly_lines = "\n".join(
        f"  {month}: ₹{amt:,.2f}"
        for month, amt in stats["monthly_data"].items()
    )
    top_cat_lines = "\n".join(
        f"  - {c['category']}: ₹{c['total']:,.2f}"
        for c in stats["top_categories"]
    )
    return f"""You are a personal finance analyst for an Indian household.
Based on the 2025 monthly spending data below, predict and analyse spending for {stats['next_month']}.

Monthly Spending Data (2025):
{monthly_lines}

Summary Statistics:
  Total Annual Spend : ₹{stats['grand_total']:,.2f}
  Average per Month  : ₹{stats['avg_monthly']:,.2f}
  Last 3-Month Avg   : ₹{stats['last3_avg']:,.2f}
  Highest Month      : {stats['highest_month']} (₹{stats['highest_month_amt']:,.2f})
  Lowest Month       : {stats['lowest_month']} (₹{stats['lowest_month_amt']:,.2f})
  Total Transactions : {stats['total_count']}

Top 5 Spending Categories:
{top_cat_lines}

Please provide:
1. Predicted spending amount for {stats['next_month']} with reasoning (2-3 sentences).
2. Which categories are likely to spike in {stats['next_month']} and why.
3. 2-3 specific tips to stay under the monthly average in {stats['next_month']}.
4. A simple budget breakdown suggestion for {stats['next_month']}.

Use ₹ symbol. Keep advice practical and specific to Indian household expenses. Be concise."""


def get_prediction(stats: dict) -> dict:
    """Call the AI service with prediction prompt."""
    import services.watsonx_service as wx
    original_build = wx._build_prompt

    def _prediction_prompt_builder(s):
        return _build_prediction_prompt(s)

    wx._build_prompt = _prediction_prompt_builder
    result = get_ai_advice(stats)
    wx._build_prompt = original_build
    return result


@bp.route("/")
def index():
    stats = _build_prediction_stats()
    return render_template(
        "predictions.html",
        stats=stats,
        prediction=None,
        error=None,
        fmt_inr=fmt_inr,
        active_page="predictions",
    )


@bp.route("/predict", methods=["POST"])
def predict():
    stats  = _build_prediction_stats()
    result = get_prediction(stats)
    return render_template(
        "predictions.html",
        stats=stats,
        prediction=result.get("advice"),
        error=result.get("error"),
        fmt_inr=fmt_inr,
        active_page="predictions",
    )
