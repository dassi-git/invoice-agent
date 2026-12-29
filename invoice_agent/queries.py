"""פונקציות השאילתה. הרשימה הזו סגורה: המודל יכול רק לבחור אחת מהן ולמלא
פרמטרים, והחישוב עצמו נעשה כאן ב-SQL. המודל אף פעם לא מחשב סכום כסף."""
import sqlite3
from dataclasses import dataclass


@dataclass
class Table:
    title: str
    columns: list[str]
    rows: list[tuple]
    total: float | None = None   # סכום כולל, כשיש משמעות לסכם


def _where(start: str | None, end: str | None, category: str | None = None,
           supplier: str | None = None, status: str | None = None) -> tuple[str, list]:
    parts, args = [], []
    if start:
        parts.append("invoice_date >= ?"); args.append(start)
    if end:
        parts.append("invoice_date <= ?"); args.append(end)
    if category:
        parts.append("category = ?"); args.append(category)
    if supplier:
        parts.append("supplier_name LIKE ?"); args.append(f"%{supplier}%")
    if status:
        parts.append("status = ?"); args.append(status)
    return (" WHERE " + " AND ".join(parts)) if parts else "", args


def total_by_category(con, start=None, end=None, category=None, **_) -> Table:
    w, a = _where(start, end, category)
    rows = con.execute(f"SELECT category, COUNT(*), ROUND(SUM(subtotal),2), ROUND(SUM(total),2) "
                       f"FROM invoices{w} GROUP BY category ORDER BY SUM(total) DESC", a).fetchall()
    return Table("הוצאות לפי קטגוריה", ["קטגוריה", "חשבוניות", "לפני מע\"מ", "כולל מע\"מ"], rows,
                 round(sum(r[3] for r in rows), 2))


def total_by_supplier(con, start=None, end=None, supplier=None, category=None, n=None, **_) -> Table:
    w, a = _where(start, end, category, supplier)
    limit = f" LIMIT {int(n)}" if n else ""
    rows = con.execute(f"SELECT supplier_name, COUNT(*), ROUND(SUM(subtotal),2), ROUND(SUM(total),2) "
                       f"FROM invoices{w} GROUP BY supplier_vat_id ORDER BY SUM(total) DESC{limit}", a).fetchall()
    return Table("הוצאות לפי ספק", ["ספק", "חשבוניות", "לפני מע\"מ", "כולל מע\"מ"], rows,
                 None if n else round(sum(r[3] for r in rows), 2))


def monthly_totals(con, start=None, end=None, category=None, supplier=None, **_) -> Table:
    w, a = _where(start, end, category, supplier)
    rows = con.execute(f"SELECT substr(invoice_date,1,7) AS m, COUNT(*), ROUND(SUM(subtotal),2), "
                       f"ROUND(SUM(vat_amount),2), ROUND(SUM(total),2) FROM invoices{w} GROUP BY m ORDER BY m", a).fetchall()
    return Table("הוצאות לפי חודש", ["חודש", "חשבוניות", "לפני מע\"מ", "מע\"מ", "כולל מע\"מ"], rows,
                 round(sum(r[4] for r in rows), 2))


def list_invoices(con, start=None, end=None, category=None, supplier=None, status=None, **_) -> Table:
    w, a = _where(start, end, category, supplier, status)
    rows = con.execute(f"SELECT invoice_date, supplier_name, invoice_number, category, total, status "
                       f"FROM invoices{w} ORDER BY invoice_date", a).fetchall()
    return Table("חשבוניות", ["תאריך", "ספק", "מספר", "קטגוריה", "כולל מע\"מ", "סטטוס"], rows,
                 round(sum(r[4] for r in rows), 2))


def list_issues(con, start=None, end=None, **_) -> Table:
    w, a = _where(start, end)
    w = w.replace("invoice_date", "i.invoice_date")
    rows = con.execute(f"SELECT i.invoice_date, i.supplier_name, i.invoice_number, s.message "
                       f"FROM issues s JOIN invoices i USING(file){w} ORDER BY i.invoice_date", a).fetchall()
    return Table("חשבוניות שדורשות בדיקה", ["תאריך", "ספק", "מספר", "הבעיה"], rows)


def vat_total(con, start=None, end=None, **_) -> Table:
    w, a = _where(start, end)
    row = con.execute(f"SELECT COUNT(*), ROUND(SUM(vat_amount),2) FROM invoices{w}", a).fetchone()
    return Table("מע\"מ תשומות", ["חשבוניות", "סך מע\"מ"], [row], row[1] or 0.0)


QUERIES = {
    "total_by_category": (total_by_category, "סכום ההוצאות לפי קטגוריה, או של קטגוריה אחת"),
    "total_by_supplier": (total_by_supplier, "סכום לפי ספק; עם n מחזיר את n הספקים היקרים ביותר"),
    "monthly_totals": (monthly_totals, "סכום ההוצאות לפי חודש, למגמה לאורך זמן"),
    "list_invoices": (list_invoices, "רשימת חשבוניות לפי סינון (קטגוריה, ספק, סטטוס)"),
    "list_issues": (list_issues, "החשבוניות שסומנו לבדיקה והסיבה"),
    "vat_total": (vat_total, "סך המע\"מ ששולם (מע\"מ תשומות)"),
}


def run_query(con: sqlite3.Connection, name: str, **params) -> Table:
    if name not in QUERIES:
        raise ValueError(f"שאילתה לא מוכרת: {name}")
    return QUERIES[name][0](con, **params)
