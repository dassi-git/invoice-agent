"""שמירת החשבוניות, החריגות והאישורים הידניים ב-SQLite."""
import hashlib
import json
import sqlite3
from datetime import datetime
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
    status TEXT                   -- ok / needs_review / approved
);
CREATE TABLE IF NOT EXISTS issues (
    file TEXT REFERENCES invoices(file),
    code TEXT, message TEXT
);
-- אישור ידני של חשבונית שסומנה. fingerprint = הנתונים שאושרו: אם החילוץ ישתנה,
-- האישור כבר לא חל, והחשבונית חוזרת לבדיקה.
CREATE TABLE IF NOT EXISTS reviews (
    file TEXT PRIMARY KEY,
    fingerprint TEXT, note TEXT, reviewed_at TEXT
);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    return con


def fingerprint(inv: Invoice) -> str:
    return hashlib.sha256(inv.model_dump_json().encode()).hexdigest()[:16]


def _approved(con: sqlite3.Connection, file: str, inv: Invoice) -> bool:
    row = con.execute("SELECT fingerprint FROM reviews WHERE file = ?", (file,)).fetchone()
    return row is not None and row[0] == fingerprint(inv)


def save(con: sqlite3.Connection, file: str, inv: Invoice, issues: list[Issue]) -> None:
    status = "ok" if not issues else "approved" if _approved(con, file, inv) else "needs_review"
    with con:
        con.execute("DELETE FROM issues WHERE file = ?", (file,))
        con.execute(
            "INSERT OR REPLACE INTO invoices VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (file, inv.supplier_name, inv.supplier_vat_id, inv.invoice_number, inv.invoice_date,
             inv.document_type, inv.category, inv.subtotal, inv.vat_amount, inv.total, inv.currency,
             json.dumps([l.model_dump() for l in inv.line_items], ensure_ascii=False), status))
        con.executemany("INSERT INTO issues VALUES (?,?,?)", [(file, i.code, i.message) for i in issues])


def pending(con: sqlite3.Connection) -> list[tuple[str, str]]:
    """חשבוניות שמחכות לבדיקה: (קובץ, תיאור קצר לרשימה)."""
    rows = con.execute("SELECT file, supplier_name, invoice_number FROM invoices "
                       "WHERE status = 'needs_review' ORDER BY invoice_date").fetchall()
    return [(f, f"{supplier} · {number} ({f})") for f, supplier, number in rows]


def approve(con: sqlite3.Connection, file: str, note: str) -> None:
    """מי שבודקת אישרה שהחשבונית בסדר (למשל: הספק הוציא חשבונית מתקנת). ההערה חובה, לתיעוד."""
    if not note.strip():
        raise ValueError("צריך לכתוב למה החשבונית אושרה")
    row = con.execute("SELECT * FROM invoices WHERE file = ?", (file,)).fetchone()
    if row is None:
        raise ValueError(f"אין חשבונית בשם {file}")
    inv = Invoice(supplier_name=row[1], supplier_vat_id=row[2], invoice_number=row[3], invoice_date=row[4],
                  document_type=row[5], category=row[6], subtotal=row[7], vat_amount=row[8], total=row[9],
                  currency=row[10], line_items=json.loads(row[11]))
    with con:
        con.execute("INSERT OR REPLACE INTO reviews VALUES (?,?,?,?)",
                    (file, fingerprint(inv), note.strip(), datetime.now().isoformat(timespec="seconds")))
        con.execute("UPDATE invoices SET status = 'approved' WHERE file = ?", (file,))
