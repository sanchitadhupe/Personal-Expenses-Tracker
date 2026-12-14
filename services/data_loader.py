"""
services/data_loader.py
Imports the Excel file into SQLite without creating duplicates.

Beginner note:
  - We check UNIQUE(transaction_id) before inserting so restarting the app
    never duplicates the sample data.
  - is_sample_data=1 marks imported rows so they're distinguishable from
    rows the user enters through the form.
"""
import os
import pandas as pd
from datetime import datetime
from database.db_manager import get_db, init_db
from database.queries import infer_festival, transaction_id_exists, insert_transaction

EXCEL_PATH = os.path.join("data", "Daily_and_Festival_Expenses_Dataset.xlsx")

# Columns the Excel file actually provides
EXCEL_COLUMNS = [
    "Transaction_ID", "Date", "Expense_Type",
    "Category", "Amount_INR", "Payment_Mode",
]

# Map Expense_Type → default essential_or_discretionary
ESSENTIALITY_MAP = {
    "Daily":    "Essential",
    "Festival": "Discretionary",
}


def load_excel_to_db(force: bool = False) -> dict:
    """
    Read the Excel Transactions sheet and upsert rows into SQLite.

    Args:
        force: If True, re-import even rows that already exist.

    Returns:
        dict with keys: inserted, skipped, errors, total_in_file
    """
    result = {"inserted": 0, "skipped": 0, "errors": [], "total_in_file": 0}

    if not os.path.exists(EXCEL_PATH):
        result["errors"].append(f"Excel file not found at: {EXCEL_PATH}")
        return result

    try:
        df = pd.read_excel(EXCEL_PATH, sheet_name="Transactions", engine="openpyxl")
    except Exception as exc:
        result["errors"].append(f"Could not read Excel: {exc}")
        return result

    # Drop rows where Transaction_ID is missing (the 6 trailing empty rows)
    df = df.dropna(subset=["Transaction_ID"])
    result["total_in_file"] = len(df)

    for _, row in df.iterrows():
        txn_id = str(row.get("Transaction_ID", "")).strip()
        if not txn_id:
            continue

        # Skip duplicates unless force=True
        if not force and transaction_id_exists(txn_id):
            result["skipped"] += 1
            continue

        try:
            # Normalise the date to YYYY-MM-DD string
            raw_date = row.get("Date")
            if isinstance(raw_date, (datetime, pd.Timestamp)):
                date_str = raw_date.strftime("%Y-%m-%d")
            else:
                date_str = str(raw_date)[:10]

            expense_type = str(row.get("Expense_Type", "Daily")).strip()
            category     = str(row.get("Category", "")).strip()
            amount       = float(row.get("Amount_INR", 0))
            payment_mode = str(row.get("Payment_Mode", "Cash")).strip()

            # Infer festival name for Festival-type rows
            month = datetime.strptime(date_str, "%Y-%m-%d").month
            festival = None
            if expense_type == "Festival":
                festival = infer_festival(month, category)

            # Infer Essential/Discretionary
            ess = ESSENTIALITY_MAP.get(expense_type, "Essential")

            data = {
                "transaction_id":             txn_id,
                "date":                       date_str,
                "expense_type":               expense_type,
                "festival":                   festival,
                "category":                   category,
                "item_or_purpose":            None,
                "quantity":                   None,
                "amount_inr":                 amount,
                "payment_mode":               payment_mode,
                "planned_or_actual":          "Actual",
                "essential_or_discretionary": ess,
                "notes":                      None,
                "is_sample_data":             1,
            }
            insert_transaction(data)
            result["inserted"] += 1

        except Exception as exc:
            result["errors"].append(f"Row {txn_id}: {exc}")

    return result


def validate_import_df(df: pd.DataFrame) -> list[str]:
    """
    Validate a user-uploaded DataFrame before importing.
    Returns a list of error strings (empty = valid).
    """
    errors = []
    required = {"Transaction_ID", "Date", "Expense_Type", "Category",
                 "Amount_INR", "Payment_Mode"}
    missing_cols = required - set(df.columns)
    if missing_cols:
        errors.append(f"Missing required columns: {', '.join(sorted(missing_cols))}")
        return errors  # can't do further checks without required cols

    valid_types = {"Daily", "Festival"}
    bad_types = set(df["Expense_Type"].dropna().unique()) - valid_types
    if bad_types:
        errors.append(f"Invalid Expense_Type values: {bad_types}")

    valid_modes = {"Cash", "UPI", "Debit Card", "Credit Card", "Net Banking"}
    bad_modes = set(df["Payment_Mode"].dropna().unique()) - valid_modes
    if bad_modes:
        errors.append(f"Invalid Payment_Mode values: {bad_modes}")

    if (pd.to_numeric(df["Amount_INR"], errors="coerce") <= 0).any():
        errors.append("Some Amount_INR values are zero or negative.")

    try:
        pd.to_datetime(df["Date"])
    except Exception:
        errors.append("Some Date values cannot be parsed.")

    return errors
