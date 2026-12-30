"""שאילתות ודוח על מסד שנבנה מהתשובות הנכונות, בלי API."""
import sqlite3
from pathlib import Path

import pytest
from openpyxl import load_workbook

from invoice_agent import db
from invoice_agent.ask import QueryPlan, format_table
from invoice_agent.pipeline import analyze
from invoice_agent.queries import run_query
from invoice_agent.report import monthly_report
from tests.test_checks import EXPECTED, to_invoice


@pytest.fixture()
def con(tmp_path: Path) -> sqlite3.Connection:
    invoices = {e["file"]: to_invoice(e) for e in EXPECTED}
    issues = analyze(invoices)
    c = db.connect(tmp_path / "t.db")
    for name, inv in invoices.items():
        db.save(c, name, inv, issues[name])
    return c


def expected_sum(pred, currency="ILS") -> float:
    return round(sum(e["total"] for e in EXPECTED if pred(e) and e["currency"] == currency), 2)


def test_total_by_category_matches_python_sum(con):
    t = run_query(con, "total_by_category", start="2026-11-01", end="2026-11-30")
    assert t.total == expected_sum(lambda e: e["invoice_date"].startswith("2026-11"))
    rent = run_query(con, "total_by_category", category="שכירות")
    assert rent.total == expected_sum(lambda e: e["category"] == "שכירות")


def test_top_suppliers_limit_and_order(con):
    t = run_query(con, "total_by_supplier", n=3)
    assert len(t.rows) == 3
    assert t.rows[0][4] >= t.rows[1][4] >= t.rows[2][4]
    assert t.total is None  # לא מסכמים רק חלק מהספקים


def test_supplier_partial_name(con):
    t = run_query(con, "list_invoices", supplier="מוניות")
    assert t.rows and all("מוניות" in r[1] for r in t.rows)


def test_issues_listed(con):
    planted = sum(1 for e in EXPECTED if e["_planted_issue"])
    assert len(run_query(con, "list_issues").rows) == planted
    assert len(run_query(con, "list_invoices", status="needs_review").rows) == planted


def test_vat_total(con):
    assert run_query(con, "vat_total").total == round(sum(e["vat_amount"] for e in EXPECTED), 2)


def test_currencies_are_not_mixed(con):
    t = run_query(con, "total_by_category", start="2026-12-01", end="2026-12-31")
    assert t.total == expected_sum(lambda e: e["invoice_date"].startswith("2026-12"))
    assert t.foreign == {"USD": expected_sum(lambda e: True, currency="USD")}
    assert "145.00 דולר" in t.total_text() and "₪" in t.total_text()
    software = [r for r in t.rows if r[0] == "תוכנה"]
    assert {r[1] for r in software} == {"ILS", "USD"}  # שורה נפרדת לכל מטבע


def test_unknown_query_rejected(con):
    with pytest.raises(ValueError):
        run_query(con, "drop_table")


def test_plan_schema_has_closed_list():
    names = QueryPlan.model_json_schema()["properties"]["query"]["enum"]
    assert "unsupported" in names and "drop_table" not in names


def test_monthly_report(con, tmp_path):
    path = monthly_report(con, "2026-12", tmp_path)
    wb = load_workbook(path)
    assert wb.sheetnames[:3] == ["לפי קטגוריה", "לפי ספק", "כל החשבוניות"]
    assert wb["לפי קטגוריה"].sheet_view.rightToLeft
    rows = {r[0]: r for r in wb["לפי קטגוריה"].iter_rows(values_only=True)}
    assert rows["סה\"כ (₪)"][-1] == expected_sum(lambda e: e["invoice_date"].startswith("2026-12"))
    assert rows["סה\"כ (USD, בלי המרה)"][-1] == expected_sum(lambda e: True, currency="USD")
    inv_sheet = list(wb["כל החשבוניות"].iter_rows(values_only=True))
    assert inv_sheet[-2][0] == "סה\"כ (₪)" and inv_sheet[-2][4] is not None  # הסכום בעמודת הסכום


def test_format_table(con):
    text = format_table(run_query(con, "vat_total"))
    assert "סה\"כ" in text and "₪" in text


def test_cache_key_follows_content(tmp_path):
    from invoice_agent.pipeline import cache_path
    a, b = tmp_path / "x.pdf", tmp_path / "y.pdf"
    a.write_bytes(b"one"); b.write_bytes(b"one")
    assert cache_path(a) == cache_path(b)          # אותו תוכן, שם אחר: אותו מטמון
    a.write_bytes(b"two")
    assert cache_path(a) != cache_path(b)          # אותו שם, תוכן אחר: מטמון חדש


def test_manual_approval_survives_rerun_but_not_changed_data(con):
    planted = sum(1 for e in EXPECTED if e["_planted_issue"])
    file, label = db.pending(con)[0]
    with pytest.raises(ValueError):
        db.approve(con, file, "  ")                     # בלי הערה אי אפשר לאשר
    db.approve(con, file, "הספק שלח חשבונית מתקנת")
    assert file not in [f for f, _ in db.pending(con)]
    assert len(run_query(con, "list_issues").rows) == planted - 1
    assert len(run_query(con, "list_invoices", status="approved").rows) == 1

    invoices = {e["file"]: to_invoice(e) for e in EXPECTED}
    issues = analyze(invoices)
    db.save(con, file, invoices[file], issues[file])    # אותה חשבונית שוב: האישור נשאר
    assert con.execute("SELECT status FROM invoices WHERE file=?", (file,)).fetchone()[0] == "approved"

    changed = invoices[file].model_copy(update={"total": invoices[file].total + 1})
    db.save(con, file, changed, issues[file])           # הנתונים השתנו: חוזרת לבדיקה
    assert con.execute("SELECT status FROM invoices WHERE file=?", (file,)).fetchone()[0] == "needs_review"


def test_old_database_gets_the_new_column(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE invoices (file TEXT PRIMARY KEY, supplier_name TEXT, supplier_vat_id TEXT, "
                "invoice_number TEXT, invoice_date TEXT, document_type TEXT, category TEXT, subtotal REAL, "
                "vat_amount REAL, total REAL, currency TEXT, line_items TEXT, status TEXT)")
    old.execute("INSERT INTO invoices VALUES ('a.pdf','x','1','2','2026-01-01','קבלה','אחר',1,0,1,'ILS','[]','ok')")
    old.commit(); old.close()
    con = db.connect(path)
    assert con.execute("SELECT file, allocation_number FROM invoices").fetchall() == [("a.pdf", None)]


def test_invoice_round_trips_through_the_database(con):
    e = next(e for e in EXPECTED if e["allocation_number"])
    assert db.load(con, e["file"]) == to_invoice(e)
