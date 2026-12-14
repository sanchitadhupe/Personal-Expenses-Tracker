"""
modules/import_export.py  –  Blueprint for Module G.
Import Excel/CSV (including Indian bank statement formats) and export filtered transactions.

Supported bank formats:
  - standard   : App's own column layout
  - hdfc       : HDFC Bank netbanking CSV export
  - axis        : Axis Bank statement CSV
  - canara      : Canara Bank statement CSV
"""
import io
import os
import csv
from datetime import datetime
from flask import (
    Blueprint, render_template, request, redirect, url_for,
    flash, send_file, Response, session,
)
import pandas as pd
from database.queries import (
    get_all_transactions, insert_transaction, infer_festival,
    get_next_transaction_id, transaction_id_exists,
    log_import, get_import_history,
)
from services.data_loader import validate_import_df
from utils.formatters import fmt_inr, fmt_date

bp = Blueprint("io", __name__, url_prefix="/io")


# ── Indian bank format column maps ────────────────────────────────────────────
# Each entry maps bank column names → standard app fields.
# "debit_col" / "credit_col": HDFC/Axis split debit & credit into separate columns.

BANK_FORMATS = {
    "hdfc": {
        "label": "HDFC Bank",
        "date_col":        "Date",
        "narration_col":   "Narration",
        "debit_col":       "Withdrawal Amt.",
        "credit_col":      "Deposit Amt.",
        "amount_col":      None,          # uses debit/credit instead
        "ref_col":         "Chq./Ref.No.",
        "note": (
            "Export from HDFC NetBanking → Accounts → Statement → Download (CSV). "
            "Covers savings/current accounts."
        ),
    },
    "axis": {
        "label": "Axis Bank",
        "date_col":        "Tran Date",
        "narration_col":   "PARTICULARS",
        "debit_col":       "DR",
        "credit_col":      "CR",
        "amount_col":      None,
        "ref_col":         "Chq No.",
        "note": (
            "Export from Axis Bank Internet Banking → Statement → Download CSV. "
            "Remove the header rows until column names appear as row 1."
        ),
    },
    "canara": {
        "label": "Canara Bank",
        "date_col":        "Transaction Date",
        "narration_col":   "Description",
        "debit_col":       "Debit",
        "credit_col":      "Credit",
        "amount_col":      None,
        "ref_col":         "Reference No",
        "note": (
            "Export from Canara Bank NetBanking → Reports → Account Statement → Export CSV."
        ),
    },
    "standard": {
        "label": "Standard (App Format)",
        "note": (
            "Use the app's own column layout: "
            "Transaction_ID, Date, Expense_Type, Category, Amount_INR, Payment_Mode …"
        ),
    },
}


def _parse_bank_df(df: pd.DataFrame, fmt: str) -> pd.DataFrame:
    """
    Convert a bank-format DataFrame into the app's standard column layout.
    Returns a DataFrame ready for insert_transaction().
    Only debit (expense) rows are kept — credit rows are skipped.
    """
    spec = BANK_FORMATS[fmt]

    date_col      = spec["date_col"]
    narration_col = spec["narration_col"]
    debit_col     = spec["debit_col"]
    credit_col    = spec["credit_col"]
    ref_col       = spec.get("ref_col")

    rows = []
    for _, row in df.iterrows():
        # Parse amount — keep only debit (expense) rows
        raw_debit = str(row.get(debit_col, "") or "").strip().replace(",", "")
        try:
            amount = float(raw_debit)
            if amount <= 0:
                continue
        except (ValueError, TypeError):
            continue   # credit row or blank — skip

        # Parse date
        raw_date = str(row.get(date_col, "")).strip()
        date_str = None
        for fmt_str in ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%b-%Y", "%Y-%m-%d"):
            try:
                date_str = datetime.strptime(raw_date, fmt_str).strftime("%Y-%m-%d")
                break
            except ValueError:
                continue
        if not date_str:
            continue   # unparseable date — skip

        narration = str(row.get(narration_col, "") or "").strip()
        ref       = str(row.get(ref_col, "") or "").strip() if ref_col else ""

        # Auto-infer category from narration keywords
        category = _infer_category(narration)

        rows.append({
            "Transaction_ID":             "",        # will be generated
            "Date":                       date_str,
            "Expense_Type":               "Daily",
            "Festival":                   "",
            "Category":                   category,
            "Item_or_Purpose":            narration[:100] if narration else "",
            "Quantity":                   "",
            "Amount_INR":                 amount,
            "Payment_Mode":               _infer_payment_mode(narration),
            "Planned_or_Actual":          "Actual",
            "Essential_or_Discretionary": "Essential",
            "Notes":                      ref[:80] if ref else "",
        })

    return pd.DataFrame(rows)


# Simple keyword → category mapper for bank narrations
_CATEGORY_KEYWORDS = [
    (["zomato", "swiggy", "restaurant", "food", "cafe", "hotel"],       "Food & Dining"),
    (["amazon", "flipkart", "myntra", "ajio", "nykaa", "meesho"],       "Online Shopping"),
    (["petrol", "fuel", "hp pump", "bpcl", "iocl", "cng"],              "Fuel & Transport"),
    (["uber", "ola", "rapido", "redbus", "irctc", "train", "bus"],      "Travel & Transport"),
    (["electricity", "bescom", "msedcl", "tpddl", "mahadiscom"],        "Utility Bills"),
    (["jio", "airtel", "vi ", "vodafone", "bsnl", "recharge"],          "Mobile & Internet"),
    (["netflix", "spotify", "youtube", "hotstar", "zee5", "prime"],     "Entertainment"),
    (["gym", "cult.fit", "yoga", "fitness"],                             "Health & Fitness"),
    (["apollo", "medplus", "medicine", "pharmacy", "hospital", "clinic"],"Medical"),
    (["school", "college", "fees", "tuition", "coaching"],               "Education"),
    (["rent", "maintenance", "society", "housing"],                      "Housing"),
    (["grocer", "bigbasket", "blinkit", "zepto", "d-mart", "reliance"], "Groceries & Vegetables"),
    (["atm", "cash withdrawal"],                                         "Cash Withdrawal"),
    (["insurance", "lic ", "premium", "policy"],                         "Insurance"),
    (["emi", "loan", "repayment"],                                       "Loan / EMI"),
]


def _infer_category(narration: str) -> str:
    text = narration.lower()
    for keywords, category in _CATEGORY_KEYWORDS:
        if any(k in text for k in keywords):
            return category
    return "Other"


def _infer_payment_mode(narration: str) -> str:
    text = narration.lower()
    if any(k in text for k in ["upi", "gpay", "phonepe", "paytm", "bhim"]):
        return "UPI"
    if any(k in text for k in ["neft", "imps", "rtgs", "netbanking", "net banking"]):
        return "Net Banking"
    if "debit" in text:
        return "Debit Card"
    if "credit" in text:
        return "Credit Card"
    return "Net Banking"


# ── Routes ────────────────────────────────────────────────────────────────────

@bp.route("/")
def index():
    history = get_import_history(limit=15)
    return render_template(
        "import_export.html",
        bank_formats=BANK_FORMATS,
        history=history,
        active_page="io",
    )


@bp.route("/import", methods=["POST"])
def import_file():
    if not session.get("user_email"):
        flash("Please log in.", "warning")
        return redirect(url_for("auth.login"))

    file       = request.files.get("file")
    bank_fmt   = request.form.get("bank_format", "standard")

    if not file or file.filename == "":
        flash("No file selected.", "error")
        return redirect(url_for("io.index"))

    if bank_fmt not in BANK_FORMATS:
        bank_fmt = "standard"

    filename = file.filename
    ext      = filename.lower()

    try:
        if ext.endswith(".xlsx") or ext.endswith(".xls"):
            df = pd.read_excel(file, engine="openpyxl")
        elif ext.endswith(".csv"):
            # Try multiple encodings common in Indian bank exports
            raw = file.read()
            for enc in ("utf-8", "utf-8-sig", "latin-1", "cp1252"):
                try:
                    df = pd.read_csv(io.StringIO(raw.decode(enc)))
                    break
                except Exception:
                    continue
            else:
                flash("Could not decode the CSV file. Try saving it as UTF-8.", "error")
                log_import(filename, bank_fmt, 0, 0, 0, 0, "failed",
                           "Encoding error")
                return redirect(url_for("io.index"))
        else:
            flash("Only .xlsx and .csv files are supported.", "error")
            return redirect(url_for("io.index"))
    except Exception as exc:
        flash(f"Could not read file: {exc}", "error")
        log_import(filename, bank_fmt, 0, 0, 0, 0, "failed", str(exc))
        return redirect(url_for("io.index"))

    # ── Convert bank format to standard layout ────────────────────────────
    if bank_fmt != "standard":
        try:
            df = _parse_bank_df(df, bank_fmt)
        except Exception as exc:
            flash(f"Could not parse {BANK_FORMATS[bank_fmt]['label']} format: {exc}", "error")
            log_import(filename, bank_fmt, 0, 0, 0, 0, "failed", str(exc))
            return redirect(url_for("io.index"))
    else:
        errors = validate_import_df(df)
        if errors:
            for e in errors:
                flash(e, "error")
            log_import(filename, bank_fmt, len(df), 0, 0, len(df),
                       "failed", "; ".join(errors[:3]))
            return redirect(url_for("io.index"))

    rows_total   = len(df)
    inserted = skipped = already_exists = 0
    import_errors = []

    for _, row in df.iterrows():
        txn_id = str(row.get("Transaction_ID", "")).strip()
        if not txn_id:
            txn_id = get_next_transaction_id()

        if transaction_id_exists(txn_id):
            already_exists += 1
            continue

        try:
            raw_date = row.get("Date")
            if isinstance(raw_date, (datetime, pd.Timestamp)):
                date_str = raw_date.strftime("%Y-%m-%d")
            else:
                date_str = str(raw_date)[:10]

            expense_type = str(row.get("Expense_Type", "Daily")).strip()
            category     = str(row.get("Category", "Other")).strip() or "Other"
            month        = datetime.strptime(date_str, "%Y-%m-%d").month
            festival     = str(row.get("Festival", "") or "").strip() or None
            if not festival and expense_type == "Festival":
                festival = infer_festival(month, category)

            data = {
                "transaction_id":             txn_id,
                "date":                       date_str,
                "expense_type":               expense_type,
                "festival":                   festival,
                "category":                   category,
                "item_or_purpose":            str(row.get("Item_or_Purpose", "") or "")[:100] or None,
                "quantity":                   float(row["Quantity"]) if pd.notna(row.get("Quantity")) else None,
                "amount_inr":                 float(row["Amount_INR"]),
                "payment_mode":               str(row.get("Payment_Mode", "Net Banking")).strip(),
                "planned_or_actual":          str(row.get("Planned_or_Actual", "Actual")).strip(),
                "essential_or_discretionary": str(row.get("Essential_or_Discretionary", "Essential")).strip(),
                "notes":                      str(row.get("Notes", "") or "")[:200] or None,
                "is_sample_data":             0,
            }
            insert_transaction(data)
            inserted += 1
        except Exception as exc:
            import_errors.append(f"Row {txn_id}: {exc}")
            skipped += 1

    # Build summary
    parts = [f"{inserted} new row(s) imported"]
    if already_exists:
        parts.append(f"{already_exists} duplicate(s) skipped")
    if skipped:
        parts.append(f"{skipped} error(s)")

    status = "success" if not skipped else ("partial" if inserted > 0 else "failed")
    flash(". ".join(parts) + ".", "success" if status != "failed" else "warning")
    if import_errors:
        for e in import_errors[:5]:
            flash(e, "warning")

    # Log this import attempt
    log_import(
        filename=filename,
        bank_format=bank_fmt,
        rows_total=rows_total,
        rows_inserted=inserted,
        rows_skipped=already_exists,
        rows_error=skipped,
        status=status,
        error_detail=("; ".join(import_errors[:3]) if import_errors else None),
    )

    return redirect(url_for("io.index"))


# ── Export helpers ────────────────────────────────────────────────────────────

import re as _re
_DATE_PAT = _re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _export_filters() -> dict:
    from database.queries import get_db
    df = request.args.get("date_from", "").strip()
    dt = request.args.get("date_to",   "").strip()

    if not _DATE_PAT.match(df) or not _DATE_PAT.match(dt):
        df = dt = ""
    elif df > dt:
        df, dt = dt, df

    if df and dt:
        try:
            db  = get_db()
            n   = db.execute(
                "SELECT COUNT(*) AS n FROM transactions WHERE date >= ? AND date <= ?",
                (df, dt)
            ).fetchone()["n"]
            if n == 0:
                df = dt = ""
        except Exception:
            df = dt = ""

    return {
        "date_from":    df,
        "date_to":      dt,
        "expense_type": request.args.get("expense_type", "All"),
        "category":     "All",
    }


@bp.route("/export/csv")
def export_csv():
    filters = _export_filters()
    rows = get_all_transactions(filters)

    def generate():
        cols = [
            "Transaction_ID","Date","Expense_Type","Festival","Category",
            "Item_or_Purpose","Quantity","Amount_INR","Payment_Mode",
            "Planned_or_Actual","Essential_or_Discretionary","Notes",
        ]
        yield ",".join(cols) + "\n"
        for r in rows:
            yield ",".join([
                str(r["transaction_id"] or ""),
                fmt_date(r["date"]),
                str(r["expense_type"] or ""),
                str(r["festival"] or ""),
                str(r["category"] or ""),
                str(r["item_or_purpose"] or ""),
                str(r["quantity"] or ""),
                str(r["amount_inr"] or ""),
                str(r["payment_mode"] or ""),
                str(r["planned_or_actual"] or ""),
                str(r["essential_or_discretionary"] or ""),
                f'"{str(r["notes"] or "")}"',
            ]) + "\n"

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return Response(
        generate(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=expenses_{ts}.csv"},
    )


@bp.route("/export/excel")
def export_excel():
    filters = _export_filters()
    rows = get_all_transactions(filters)

    data = [{
        "Transaction_ID":             r["transaction_id"],
        "Date":                       fmt_date(r["date"]),
        "Expense_Type":               r["expense_type"],
        "Festival":                   r["festival"],
        "Category":                   r["category"],
        "Item_or_Purpose":            r["item_or_purpose"],
        "Quantity":                   r["quantity"],
        "Amount_INR":                 r["amount_inr"],
        "Payment_Mode":               r["payment_mode"],
        "Planned_or_Actual":          r["planned_or_actual"],
        "Essential_or_Discretionary": r["essential_or_discretionary"],
        "Notes":                      r["notes"],
    } for r in rows]

    df  = pd.DataFrame(data)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Transactions")
    buf.seek(0)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return send_file(
        buf,
        as_attachment=True,
        download_name=f"expenses_{ts}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
