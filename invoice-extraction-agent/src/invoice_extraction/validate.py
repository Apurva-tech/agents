"""Code-side checks. Never fixes a number: returns (code, detail) failures; empty = confirmed."""
from datetime import date

from .models import Invoice

TOL = 1  # cents


def _date(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def check_invoice(inv: Invoice) -> list[tuple[str, str]]:
    f = []
    for k in ("invoice_number", "vendor", "invoice_date", "total"):
        v = getattr(inv, k)
        if v is None or not str(v).strip():
            f.append(("missing_field", k))
    if not inv.line_items:
        f.append(("missing_field", "line_items"))

    d1, d2 = _date(inv.invoice_date), _date(inv.due_date)
    if inv.invoice_date and not d1:
        f.append(("bad_date", f"invoice_date {inv.invoice_date!r}"))
    if inv.due_date and not d2:
        f.append(("bad_date", f"due_date {inv.due_date!r}"))
    if d1 and d2 and d2 < d1:
        f.append(("bad_date", "due_date before invoice_date"))

    amounts = []
    for i, l in enumerate(inv.line_items, 1):
        if None in (l.quantity, l.unit_price, l.amount):
            f.append(("missing_field", f"line {i} qty/price/amount"))
            continue
        amounts.append(l.amount)
        if abs(round(l.quantity * l.unit_price) - l.amount) > TOL:
            f.append(("line_math", f"line {i}: {l.quantity}x{l.unit_price}!={l.amount}"))

    money = [inv.subtotal, inv.tax, inv.shipping, inv.discount, inv.total, *amounts]
    if any(m < 0 for m in money if m is not None):
        f.append(("negative_amount", "negative value"))

    if len(amounts) == len(inv.line_items) and amounts:
        s = sum(amounts)
        if inv.subtotal is not None and abs(s - inv.subtotal) > TOL:
            f.append(("subtotal_mismatch", f"lines sum {s} != subtotal {inv.subtotal}"))
        if inv.total is not None:
            base = s if inv.subtotal is None else inv.subtotal
            exp = base + (inv.tax or 0) + (inv.shipping or 0) - (inv.discount or 0)
            if abs(exp - inv.total) > TOL:
                f.append(("total_mismatch", f"computed {exp} != total {inv.total}"))
    return f
