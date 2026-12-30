"""כל התהליך על הפלט האמיתי של המודל, שנשמר ב-samples/extractions בהרצת measure.py.

בלי API: אם קוד ינסה לשלוח חשבונית למודל, הבדיקה נכשלת. כך כל שינוי בכללים
נבדק מול מה שהמודל באמת חילץ, כולל טעויות החילוץ שלו, ולא רק מול התשובות הנכונות.
"""
import json
from pathlib import Path

import pytest

from invoice_agent import pipeline
from scripts.try_one import compare

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = {e["file"]: e for e in json.loads((ROOT / "samples/expected.json").read_text(encoding="utf-8"))}
FILES = [ROOT / "samples" / name for name in EXPECTED]
MIN_ACCURACY = 0.99   # במדידה האחרונה: ראו README


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setattr(pipeline, "CACHE", tmp_path_factory.mktemp("empty"))   # רק מה שנשמר בגיט

    def no_api(path):
        raise AssertionError(f"{path.name}: אין פלט שמור, והבדיקה לא שולחת ל-API")
    mp.setattr(pipeline, "extract", no_api)
    res = pipeline.run(FILES, db_path=tmp_path_factory.mktemp("db") / "t.db")
    mp.undo()
    return res


def test_every_sample_has_a_recorded_extraction(result):
    assert result.errors == {} and result.api_calls == 0 and len(result.invoices) == len(FILES)


def test_rules_catch_exactly_the_planted_issues_on_real_output(result):
    flagged = {n: sorted({i.code for i in found}) for n, found in result.issues.items() if found}
    planted = {n: [e["_planted_issue"]] for n, e in EXPECTED.items() if e["_planted_issue"]}
    assert flagged == planted


def test_extraction_accuracy(result):
    rows = [r for name, inv in result.invoices.items() for r in compare(inv.model_dump(), EXPECTED[name])]
    accuracy = sum(r[3] for r in rows) / len(rows)
    assert accuracy >= MIN_ACCURACY, f"{accuracy:.1%}"


def test_bank_reconciliation_on_real_output(result):
    from invoice_agent.reconcile import read_statement, reconcile
    planted = json.loads((ROOT / "samples/bank_expected.json").read_text(encoding="utf-8"))
    r = reconcile(result.invoices, read_statement(ROOT / "samples/bank_statement.csv"))
    assert r.unpaid == planted["unpaid"] and [f for _, f in r.double_paid] == planted["double_paid"]
    assert [l.reference for l in r.unknown] == planted["unknown_payments"]
