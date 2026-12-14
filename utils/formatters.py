"""
utils/formatters.py
Currency, date, and percentage formatting helpers.
"""
from datetime import datetime


def fmt_inr(amount: float | int | None) -> str:
    """Format a number as Indian Rupees: ₹1,23,456.78"""
    if amount is None:
        return "₹0.00"
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return "₹0.00"
    # Indian numbering: last 3 digits, then groups of 2
    neg = amount < 0
    amount = abs(amount)
    integer_part = int(amount)
    decimal_part  = f"{amount - integer_part:.2f}"[1:]  # ".xx"

    s = str(integer_part)
    if len(s) <= 3:
        formatted = s
    else:
        last3 = s[-3:]
        rest  = s[:-3]
        # group 'rest' in pairs from the right
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        groups.insert(0, rest)
        formatted = ",".join(groups) + "," + last3

    result = f"₹{formatted}{decimal_part}"
    return f"-{result}" if neg else result


def fmt_date(date_str: str | None) -> str:
    """Convert YYYY-MM-DD to DD-MM-YYYY for display."""
    if not date_str:
        return ""
    try:
        return datetime.strptime(date_str[:10], "%Y-%m-%d").strftime("%d-%m-%Y")
    except ValueError:
        return date_str


def fmt_pct(value: float, total: float) -> str:
    """Return '34.5%' string."""
    if not total:
        return "0.0%"
    return f"{value / total * 100:.1f}%"


MONTH_NAMES = {
    "01": "Jan", "02": "Feb", "03": "Mar", "04": "Apr",
    "05": "May", "06": "Jun", "07": "Jul", "08": "Aug",
    "09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec",
}


def month_label(month_num: str) -> str:
    """'05' → 'May'"""
    return MONTH_NAMES.get(str(month_num).zfill(2), month_num)
