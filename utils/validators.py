"""
utils/validators.py
Input validation for transaction forms and imported data.
"""
from datetime import datetime

VALID_EXPENSE_TYPES  = ["Daily", "Festival"]
VALID_PAYMENT_MODES  = ["Cash", "UPI", "Debit Card", "Credit Card", "Net Banking"]
VALID_PLAN_ACTUAL    = ["Planned", "Actual"]
VALID_ESSENTIALITY   = ["Essential", "Discretionary"]


def validate_transaction_form(form: dict) -> list[str]:
    """
    Validate form data for add/edit transaction.
    Returns a list of error strings. Empty list = valid.
    """
    errors = []

    # Date
    date_str = form.get("date", "").strip()
    if not date_str:
        errors.append("Date is required.")
    else:
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            errors.append("Date must be in YYYY-MM-DD format.")

    # Expense type
    if form.get("expense_type") not in VALID_EXPENSE_TYPES:
        errors.append(f"Expense Type must be one of: {', '.join(VALID_EXPENSE_TYPES)}.")

    # Category
    if not form.get("category", "").strip():
        errors.append("Category is required.")

    # Amount
    try:
        amount = float(form.get("amount_inr", 0))
        if amount <= 0:
            raise ValueError
    except (TypeError, ValueError):
        errors.append("Amount must be a positive number.")

    # Payment mode
    if form.get("payment_mode") not in VALID_PAYMENT_MODES:
        errors.append(f"Payment Mode must be one of: {', '.join(VALID_PAYMENT_MODES)}.")

    # Optional field validations
    if form.get("planned_or_actual") and form["planned_or_actual"] not in VALID_PLAN_ACTUAL:
        errors.append(f"Planned/Actual must be one of: {', '.join(VALID_PLAN_ACTUAL)}.")

    if form.get("essential_or_discretionary") and \
            form["essential_or_discretionary"] not in VALID_ESSENTIALITY:
        errors.append(f"Essential/Discretionary must be one of: {', '.join(VALID_ESSENTIALITY)}.")

    # Quantity (optional but must be positive if provided)
    qty = form.get("quantity", "")
    if qty not in ("", None):
        try:
            if float(qty) <= 0:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("Quantity must be a positive number if provided.")

    return errors


def validate_budget_form(form: dict) -> list[str]:
    errors = []
    try:
        amount = float(form.get("budget_amt", 0))
        if amount <= 0:
            raise ValueError
    except (TypeError, ValueError):
        errors.append("Budget amount must be a positive number.")
    return errors
