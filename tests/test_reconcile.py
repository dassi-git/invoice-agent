"""התאמת בנקים על התשובות הנכונות ועל מקרים קטנים, בלי API."""
import json
from datetime import date
from pathlib import Path

from invoice_agent.reconcile import BankLine, read_statement, reconcile
from tests.test_checks import EXPECTED, to_invoice

ROOT = Path(__file__).resolve().parent.parent
PLANTED = json.loads((ROOT / "samples/bank_expected.json").read_text(encoding="utf-8"))
INVOICES = {e["file"]: to_invoice(e) for e in EXPECTED}


def summary(r) -> dict:
    return {"unpaid": r.unpaid, "double_paid": [f for _, f in r.double_paid],
            "unknown_payments": [l.reference for l in r.unknown], "foreign": r.foreign,
            "paid_otherwise": r.paid_otherwise}


def test_sample_statement_finds_exactly_the_planted_cases():
    r = reconcile(INVOICES, read_statement(ROOT / "samples/bank_statement.csv"))
    assert summary(r) == PLANTED
    assert len({f for _, f in r.matched}) == len(r.matched)  # כל חשבונית שולמה פעם אחת לכל היותר


def test_credit_lines_are_ignored():
    lines = read_statement(ROOT / "samples/bank_statement.csv")
    assert all(l.amount > 0 for l in lines) and not any("הפקדה" in l.description for l in lines)


def inv(name, vat, number, day, total, doc="חשבונית מס"):
    return to_invoice(dict(EXPECTED[0], supplier_name=name, supplier_vat_id=vat, invoice_number=number,
                           invoice_date=day, total=total, document_type=doc))


def test_same_amount_two_suppliers_goes_by_name():
    invoices = {"a": inv("מוניות הדרך", "1", "10", "2026-11-01", 100.0),
                "b": inv("מוניות העיר הלבנה", "2", "20", "2026-11-01", 100.0)}
    r = reconcile(invoices, [BankLine(date(2026, 11, 5), "העברה למוניות העיר הלבנה", "r1", 100.0)])
    assert [(l.reference, f) for l, f in r.matched] == [("r1", "b")] and r.unpaid == ["a"]


def test_no_guessing_between_two_candidates():
    invoices = {"a": inv("ספק א", "1", "10", "2026-11-01", 100.0), "b": inv("ספק ב", "2", "20", "2026-11-02", 100.0)}
    r = reconcile(invoices, [BankLine(date(2026, 11, 5), "העברה בנקאית", "r1", 100.0)])
    assert r.matched == [] and [l.reference for l in r.unknown] == ["r1"]


def test_payment_before_invoice_or_too_late_is_not_matched():
    invoices = {"a": inv("נכסי הגבעה", "1", "10", "2026-11-10", 500.0)}
    early = BankLine(date(2026, 11, 1), "הוראת קבע נכסי הגבעה", "r1", 500.0)
    late = BankLine(date(2027, 3, 1), "הוראת קבע נכסי הגבעה", "r2", 500.0)
    r = reconcile(invoices, [early, late])
    assert len(r.unknown) == 2 and r.unpaid == ["a"]


def test_duplicate_invoice_is_one_debt():
    a = inv("אופיס פלוס", "1", "10", "2026-11-01", 100.0)
    r = reconcile({"a": a, "a_copy": a}, [BankLine(date(2026, 11, 3), "העברה לאופיס פלוס", "r1", 100.0)])
    assert len(r.matched) == 1 and r.unpaid == [] and r.double_paid == []
