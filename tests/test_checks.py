"""בדיקת החשבון והחריגות על התשובות הנכונות, בלי API.

אם הכללים תופסים בדיוק את המקרים שהוכנסו בכוונה, ולא שום דבר אחר,
אז כל טעות בהרצה האמיתית תבוא מהחילוץ ולא מהכללים.
"""
import json
from datetime import date
from pathlib import Path

import pytest

from invoice_agent.models import Invoice
from invoice_agent.pipeline import analyze
from invoice_agent.validate import check_fields, check_math, valid_israeli_id

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = json.loads((ROOT / "samples/expected.json").read_text(encoding="utf-8"))


def to_invoice(e: dict) -> Invoice:
    return Invoice.model_validate({k: v for k, v in e.items() if not k.startswith("_") and k != "file"})


def test_rules_flag_exactly_the_planted_cases():
    invoices = {e["file"]: to_invoice(e) for e in EXPECTED}
    issues = analyze(invoices)
    flagged = {name: sorted({i.code for i in found}) for name, found in issues.items() if found}
    planted = {e["file"]: [e["_planted_issue"]] for e in EXPECTED if e["_planted_issue"]}
    assert flagged == planted


def test_clean_invoice_has_no_issues():
    assert check_math(to_invoice(EXPECTED[0])) == []


def test_math_mismatch_message_shows_numbers():
    bad = next(e for e in EXPECTED if e["_planted_issue"] == "math_mismatch")
    msgs = [i.message for i in check_math(to_invoice(bad))]
    assert any(f"{bad['total']:,.2f}" in m for m in msgs)


def test_receipt_skips_vat_rule():
    e = dict(EXPECTED[0], document_type="קבלה", vat_amount=0.0, total=EXPECTED[0]["subtotal"])
    assert [i.code for i in check_math(to_invoice(e))] == []


def test_foreign_currency_skips_israeli_vat():
    usd = next(e for e in EXPECTED if e["currency"] == "USD")
    assert check_math(to_invoice(usd)) == []
    # אותה חשבונית בשקלים בלי מע"מ כן צריכה להיתפס
    codes = [i.code for i in check_math(to_invoice(dict(usd, currency="ILS", document_type="חשבונית מס")))]
    assert codes == ["wrong_vat_rate"]


@pytest.mark.parametrize("number,ok", [
    ("515429389", True),    # תקין
    ("515249389", False),   # שתי ספרות סמוכות הוחלפו
    ("515429388", False),   # ספרה אחרונה שגויה
    ("34518829", True),     # 8 ספרות: משלימים 0 משמאל
    ("51-542938", False),   # לא ספרות בלבד
    ("1234567890", False),  # ארוך מדי
])
def test_israeli_id_check_digit(number, ok):
    assert valid_israeli_id(number) is ok


def test_foreign_supplier_skips_israeli_id_check():
    usd = to_invoice(next(e for e in EXPECTED if e["currency"] == "USD"))
    assert not valid_israeli_id(usd.supplier_vat_id)   # מספר חברה אמריקאי
    assert check_fields(usd) == []


def test_bad_dates():
    inv = to_invoice(EXPECTED[0])
    assert check_fields(inv.model_copy(update={"invoice_date": "2026-13-40"}))[0].code == "bad_date"
    future = inv.model_copy(update={"invoice_date": "2027-01-15"})
    assert [i.code for i in check_fields(future, today=date(2026, 12, 29))] == ["bad_date"]
    assert check_fields(future, today=date(2027, 2, 1)) == []
