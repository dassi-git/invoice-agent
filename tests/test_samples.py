"""בודק שחשבוניות הדמה וקובץ התשובות עקביים, בלי API."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from config import VAT_RATE  # noqa: E402
from invoice_agent.extract import _file_block  # noqa: E402
from invoice_agent.models import Invoice  # noqa: E402

EXPECTED = json.loads((ROOT / "samples/expected.json").read_text(encoding="utf-8"))


def test_thirty_invoices_and_files_exist():
    assert len(EXPECTED) == 30
    for e in EXPECTED:
        assert (ROOT / "samples" / e["file"]).exists(), e["file"]


@pytest.mark.parametrize("e", EXPECTED, ids=lambda e: e["file"])
def test_expected_matches_model(e):
    Invoice.model_validate({k: v for k, v in e.items() if not k.startswith("_") and k != "file"})


@pytest.mark.parametrize("e", [e for e in EXPECTED if e["_planted_issue"] in (None, "duplicate", "amount_outlier")],
                         ids=lambda e: e["file"])
def test_clean_invoices_add_up(e):
    assert round(sum(l["total"] for l in e["line_items"]), 2) == e["subtotal"]
    assert e["vat_amount"] == round(e["subtotal"] * VAT_RATE + 1e-9, 2)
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


def test_file_blocks():
    assert _file_block(ROOT / "samples/inv_01.pdf")["type"] == "document"
    assert _file_block(ROOT / "samples/inv_04.png")["type"] == "image"
    with pytest.raises(ValueError):
        _file_block(ROOT / "samples/expected.json")


def test_schema_builds():
    schema = Invoice.model_json_schema()
    assert "supplier_name" in schema["required"]
