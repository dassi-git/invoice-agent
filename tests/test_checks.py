"""בדיקת החשבון והחריגות על התשובות הנכונות, בלי API.

אם הכללים תופסים בדיוק את המקרים שהוכנסו בכוונה, ולא שום דבר אחר,
אז כל טעות בהרצה האמיתית תבוא מהחילוץ ולא מהכללים.
"""
import json
from pathlib import Path

from invoice_agent.models import Invoice
from invoice_agent.pipeline import analyze
from invoice_agent.validate import check_math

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
