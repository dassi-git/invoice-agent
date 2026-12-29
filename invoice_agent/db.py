"""שמירת החשבוניות והחריגות ב-SQLite."""
import json
import sqlite3
from pathlib import Path

from .models import Invoice
from .validate import Issue

SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices (
    file TEXT PRIMARY KEY,
    supplier_name TEXT, supplier_vat_id TEXT, invoice_number TEXT,
    invoice_date TEXT, document_type TEXT, category TEXT,
    subtotal REAL, vat_amount REAL, total REAL, currency TEXT,
    line_items TEXT,              -- JSON
    status TEXT                   -- ok / needs_review
);
CREATE TABLE IF NOT EXISTS issues (
    file TEXT REFERENCES invoices(file),
    code TEXT, message TEXT
);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    return con


def save(con: sqlite3.Connection, file: str, inv: Invoice, issues: list[Issue]) -> None:
    status = "needs_review" if issues else "ok"
    with con:
        con.execute("DELETE FROM issues WHERE file = ?", (file,))
        con.execute(
            "INSERT OR REPLACE INTO invoices VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (file, inv.supplier_name, inv.supplier_vat_id, inv.invoice_number, inv.invoice_date,
             inv.document_type, inv.category, inv.subtotal, inv.vat_amount, inv.total, inv.currency,
             json.dumps([l.model_dump() for l in inv.line_items], ensure_ascii=False), status))
        con.executemany("INSERT INTO issues VALUES (?,?,?)", [(file, i.code, i.message) for i in issues])
