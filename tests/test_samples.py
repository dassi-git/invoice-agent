"""בודק שחשבוניות הדמה וקובץ התשובות עקביים, בלי API."""
import json
import sys
from pathlib import Path

import pypdfium2
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from config import VAT_RATE  # noqa: E402
from invoice_agent.extract import _file_block  # noqa: E402
from invoice_agent.models import Invoice  # noqa: E402

EXPECTED = json.loads((ROOT / "samples/expected.json").read_text(encoding="utf-8"))


def test_all_invoices_and_files_exist():
    assert len(EXPECTED) == 36  # 30 רגילות + 6 קשות (make_hard_samples.py)
    for e in EXPECTED:
        assert (ROOT / "samples" / e["file"]).exists(), e["file"]


@pytest.mark.parametrize("e", EXPECTED, ids=lambda e: e["file"])
def test_expected_matches_model(e):
    Invoice.model_validate({k: v for k, v in e.items() if not k.startswith("_") and k != "file"})


@pytest.mark.parametrize("e", [e for e in EXPECTED if e["_planted_issue"] in (None, "duplicate", "amount_outlier")],
                         ids=lambda e: e["file"])
def test_clean_invoices_add_up(e):
    assert round(sum(l["total"] for l in e["line_items"]), 2) == e["subtotal"]
    no_vat = e["document_type"] == "קבלה" or e["currency"] != "ILS"
    assert e["vat_amount"] == (0.0 if no_vat else round(e["subtotal"] * VAT_RATE + 1e-9, 2))
    assert round(e["subtotal"] + e["vat_amount"], 2) == e["total"]


def test_planted_issues():
    by = {}
    for e in EXPECTED:
        by.setdefault(e["_planted_issue"], []).append(e)
    math = by["math_mismatch"][0]
    assert round(math["subtotal"] + math["vat_amount"], 2) != math["total"]
    vat = by["wrong_vat_rate"][0]
    assert vat["vat_amount"] != round(vat["subtotal"] * VAT_RATE, 2)
    for dup in by["duplicate"]:
        twins = [e for e in EXPECTED if e["invoice_number"] == dup["invoice_number"]
                 and e["supplier_vat_id"] == dup["supplier_vat_id"]]
        assert len(twins) == 2
    assert len(by["amount_outlier"]) == 1


def test_hard_samples():
    kinds = {e["_file_kind"]: e for e in EXPECTED[30:]}
    assert set(kinds) == {"pdf_2_pages", "pdf_english_usd", "pdf_receipt_exempt", "bad_scan", "dim_photo",
                          "pdf_invalid_vat_id"}
    assert len(pypdfium2.PdfDocument(str(ROOT / "samples" / kinds["pdf_2_pages"]["file"]))) == 2
    assert kinds["pdf_english_usd"]["currency"] == "USD" and kinds["pdf_english_usd"]["vat_amount"] == 0
    assert kinds["pdf_receipt_exempt"]["document_type"] == "קבלה"
    # ספקים חדשים, פעם אחת כל אחד: כלל הסכום החריג לא אמור לגעת בהם
    ids = [e["supplier_vat_id"] for e in EXPECTED]
    assert all(ids.count(e["supplier_vat_id"]) == 1 for e in EXPECTED[30:])


def test_file_blocks():
    assert _file_block(ROOT / "samples/inv_01.pdf")["type"] == "document"
    assert _file_block(ROOT / "samples/inv_04.png")["type"] == "image"
    assert _file_block(ROOT / "samples/inv_34.jpg")["source"]["media_type"] == "image/jpeg"
    with pytest.raises(ValueError):
        _file_block(ROOT / "samples/expected.json")


def test_schema_builds():
    schema = Invoice.model_json_schema()
    assert "supplier_name" in schema["required"]


def test_vat_ids_are_valid_except_the_planted_one():
    from invoice_agent.validate import valid_israeli_id
    bad = {e["file"] for e in EXPECTED if e["currency"] == "ILS" and not valid_israeli_id(e["supplier_vat_id"])}
    assert bad == {e["file"] for e in EXPECTED if e["_planted_issue"] == "invalid_vat_id"}
