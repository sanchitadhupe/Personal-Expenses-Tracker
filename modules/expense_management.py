"""
modules/expense_management.py  –  Blueprint for Module B.
Add / view / edit / delete transactions with full validation.
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from database.queries import (
    get_all_transactions, get_transaction, insert_transaction,
    update_transaction, delete_transaction, get_next_transaction_id,
    get_unique_categories, get_custom_categories, infer_festival,
)
from utils.validators import validate_transaction_form
from utils.formatters import fmt_inr, fmt_date
from datetime import datetime

bp = Blueprint("expenses", __name__, url_prefix="/expenses")

@bp.before_request
def require_login():
    if not session.get("user_email"):
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("auth.login"))

PAYMENT_MODES  = ["Cash", "UPI", "Debit Card", "Credit Card", "Net Banking"]
EXPENSE_TYPES  = ["Daily", "Festival"]
PLAN_ACTUAL    = ["Actual", "Planned"]
ESSENTIALITY   = ["Essential", "Discretionary"]


@bp.route("/")
def list_expenses():
    filters = {
        "date_from":    request.args.get("date_from", ""),
        "date_to":      request.args.get("date_to", ""),
        "expense_type": request.args.get("expense_type", "All"),
        "category":     request.args.get("category", "All"),
        "payment_mode": request.args.get("payment_mode", "All"),
        "search":       request.args.get("search", ""),
        "amount_min":   request.args.get("amount_min", ""),
        "amount_max":   request.args.get("amount_max", ""),
    }
    transactions = get_all_transactions(filters)
    categories   = ["All"] + sorted(set(get_unique_categories() + get_custom_categories()))

    total_shown = sum(r["amount_inr"] for r in transactions)

    return render_template(
        "expenses/list.html",
        transactions=transactions,
        filters=filters,
        categories=categories,
        payment_modes=["All"] + PAYMENT_MODES,
        expense_types=["All"] + EXPENSE_TYPES,
        total_shown=total_shown,
        fmt_inr=fmt_inr,
        fmt_date=fmt_date,
        active_page="expenses",
    )


@bp.route("/add", methods=["GET", "POST"])
def add_expense():
    form_data = {}
    errors    = []

    if request.method == "POST":
        form_data = request.form.to_dict()
        errors    = validate_transaction_form(form_data)

        if not errors:
            expense_type = form_data.get("expense_type", "Daily")
            category     = form_data.get("category", "").strip()
            date_str     = form_data.get("date", "")
            month        = datetime.strptime(date_str, "%Y-%m-%d").month if date_str else 1
            festival     = form_data.get("festival", "").strip() or None
            if not festival and expense_type == "Festival":
                festival = infer_festival(month, category)

            data = {
                "transaction_id":             get_next_transaction_id(),
                "date":                       date_str,
                "expense_type":               expense_type,
                "festival":                   festival,
                "category":                   category,
                "item_or_purpose":            form_data.get("item_or_purpose", "").strip() or None,
                "quantity":                   float(form_data["quantity"]) if form_data.get("quantity") else None,
                "amount_inr":                 float(form_data["amount_inr"]),
                "payment_mode":               form_data.get("payment_mode", "Cash"),
                "planned_or_actual":          form_data.get("planned_or_actual", "Actual"),
                "essential_or_discretionary": form_data.get("essential_or_discretionary", "Essential"),
                "notes":                      form_data.get("notes", "").strip() or None,
                "is_sample_data":             0,
            }
            insert_transaction(data)
            flash(f"Transaction {data['transaction_id']} added successfully!", "success")
            return redirect(url_for("expenses.list_expenses"))

    return render_template(
        "expenses/form.html",
        form_data=form_data,
        errors=errors,
        categories=sorted(set(get_unique_categories() + get_custom_categories())),
        payment_modes=PAYMENT_MODES,
        expense_types=EXPENSE_TYPES,
        plan_actual=PLAN_ACTUAL,
        essentiality=ESSENTIALITY,
        mode="add",
        active_page="expenses",
    )


@bp.route("/edit/<txn_id>", methods=["GET", "POST"])
def edit_expense(txn_id: str):
    txn    = get_transaction(txn_id)
    errors = []

    if txn is None:
        flash(f"Transaction {txn_id} not found.", "error")
        return redirect(url_for("expenses.list_expenses"))

    if request.method == "POST":
        form_data = request.form.to_dict()
        errors    = validate_transaction_form(form_data)

        if not errors:
            expense_type = form_data.get("expense_type", "Daily")
            category     = form_data.get("category", "").strip()
            date_str     = form_data.get("date", "")
            month        = datetime.strptime(date_str, "%Y-%m-%d").month if date_str else 1
            festival     = form_data.get("festival", "").strip() or None
            if not festival and expense_type == "Festival":
                festival = infer_festival(month, category)

            data = {
                "date":                       date_str,
                "expense_type":               expense_type,
                "festival":                   festival,
                "category":                   category,
                "item_or_purpose":            form_data.get("item_or_purpose", "").strip() or None,
                "quantity":                   float(form_data["quantity"]) if form_data.get("quantity") else None,
                "amount_inr":                 float(form_data["amount_inr"]),
                "payment_mode":               form_data.get("payment_mode", "Cash"),
                "planned_or_actual":          form_data.get("planned_or_actual", "Actual"),
                "essential_or_discretionary": form_data.get("essential_or_discretionary", "Essential"),
                "notes":                      form_data.get("notes", "").strip() or None,
            }
            update_transaction(txn_id, data)
            flash(f"Transaction {txn_id} updated.", "success")
            return redirect(url_for("expenses.list_expenses"))
    else:
        form_data = dict(txn)

    return render_template(
        "expenses/form.html",
        form_data=form_data,
        errors=errors,
        txn_id=txn_id,
        categories=sorted(set(get_unique_categories() + get_custom_categories())),
        payment_modes=PAYMENT_MODES,
        expense_types=EXPENSE_TYPES,
        plan_actual=PLAN_ACTUAL,
        essentiality=ESSENTIALITY,
        mode="edit",
        active_page="expenses",
    )


@bp.route("/delete/<txn_id>", methods=["POST"])
def delete_expense(txn_id: str):
    txn = get_transaction(txn_id)
    if txn is None:
        flash(f"Transaction {txn_id} not found.", "error")
    else:
        delete_transaction(txn_id)
        flash(f"Transaction {txn_id} deleted.", "success")
    return redirect(url_for("expenses.list_expenses"))
