from invoice_extraction.models import Invoice
from invoice_extraction.validate import check_invoice


def inv(**kw):
    base = dict(invoice_number="A1", vendor="V", invoice_date="2026-01-01", due_date="2026-02-01",
                line_items=[dict(quantity=2, unit_price=500, amount=1000)], subtotal=1000, total=1000)
    return Invoice(**{**base, **kw})


def codes(i):
    return {c for c, _ in check_invoice(i)}


def test_clean():
    assert codes(inv()) == set()


def test_lines_do_not_match_total():  # the first test
    assert codes(inv(total=1500)) == {"total_mismatch"}


def test_tax_shipping_discount():
    assert codes(inv(tax=80, shipping=120, discount=100, total=1100)) == set()


def test_one_cent_tolerance():
    assert codes(inv(total=1001)) == set()
    assert codes(inv(total=1002)) == {"total_mismatch"}


def test_line_math():
    assert codes(inv(line_items=[dict(quantity=2, unit_price=500, amount=1200)], subtotal=1200, total=1200)) == {"line_math"}


def test_subtotal_mismatch():
    assert "subtotal_mismatch" in codes(inv(subtotal=900))


def test_missing_fields():
    assert codes(inv(invoice_number=" ", total=None)) == {"missing_field"}
    assert codes(inv(line_items=[])) == {"missing_field"}


def test_dates():
    assert codes(inv(invoice_date="2026-02-31")) == {"bad_date"}
    assert codes(inv(due_date="2025-12-31")) == {"bad_date"}


def test_negative():
    assert "negative_amount" in codes(inv(tax=-5))
