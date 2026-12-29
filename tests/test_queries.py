"""שאילתות ודוח על מסד שנבנה מהתשובות הנכונות, בלי API."""
import json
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


def expected_sum(pred) -> float:
    return round(sum(e["total"] for e in EXPECTED if pred(e)), 2)


def test_total_by_category_matches_python_sum(con):
    t = run_query(con, "total_by_category", start="2026-11-01", end="2026-11-30")
    assert t.total == expected_sum(lambda e: e["invoice_date"].startswith("2026-11"))
    rent = run_query(con, "total_by_category", category="שכירות")
    assert rent.total == expected_sum(lambda e: e["category"] == "שכירות")


def test_top_suppliers_limit_and_order(con):
    t = run_query(con, "total_by_supplier", n=3)
    assert len(t.rows) == 3
    assert t.rows[0][3] >= t.rows[1][3] >= t.rows[2][3]
    assert t.total is None  # לא מסכמים רק חלק מהספקים


def test_supplier_partial_name(con):
    t = run_query(con, "list_invoices", supplier="מוניות")
    assert t.rows and all("מוניות" in r[1] for r in t.rows)


def test_issues_listed(con):
    assert len(run_query(con, "list_issues").rows) == 5
    assert len(run_query(con, "list_invoices", status="needs_review").rows) == 5


def test_vat_total(con):
    assert run_query(con, "vat_total").total == round(sum(e["vat_amount"] for e in EXPECTED), 2)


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
    totals_row = [c.value for c in wb["לפי קטגוריה"][wb["לפי קטגוריה"].max_row]]
    assert totals_row[-1] == expected_sum(lambda e: e["invoice_date"].startswith("2026-12"))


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
