"""פונקציות השאילתה. הרשימה הזו סגורה: המודל יכול רק לבחור אחת מהן ולמלא
פרמטרים, והחישוב עצמו נעשה כאן ב-SQL. המודל אף פעם לא מחשב סכום כסף.

סכומים במטבעות שונים לא מחברים יחד: כל סיכום מקובץ גם לפי מטבע, ה"סה"כ"
הוא בשקלים בלבד, ומטבע זר מוצג לידו בנפרד (בלי המרה, כי אין כאן שער)."""
import sqlite3
from dataclasses import dataclass, field

HOME = "ILS"
CURRENCY_NAMES = {"USD": "דולר", "EUR": "אירו", "GBP": "ליש\"ט"}  # לתצוגה בעברית


@dataclass
class Table:
    title: str
    columns: list[str]
    rows: list[tuple]
    total: float | None = None   # סכום כולל בשקלים, כשיש משמעות לסכם
    foreign: dict[str, float] = field(default_factory=dict)  # סכומים במטבע זר, בנפרד
    total_col: int = -1          # באיזו עמודה עומד הסכום (לשורת הסה"כ בדוח)

    def total_text(self) -> str:
        if self.total is None:
            return ""
        text = f"סה\"כ: {self.total:,.2f} ₪"
        if self.foreign:
            text += " | בנוסף, בלי המרה: " + ", ".join(f"{v:,.2f} {CURRENCY_NAMES.get(c, c)}"
                                                       for c, v in sorted(self.foreign.items()))
        return text


def _totals(rows: list[tuple], amount: int, currency: int) -> tuple[float, dict[str, float]]:
    home, foreign = 0.0, {}
    for r in rows:
        if r[currency] == HOME:
            home += r[amount]
        else:
            foreign[r[currency]] = round(foreign.get(r[currency], 0.0) + r[amount], 2)
    return round(home, 2), foreign


def _where(start: str | None, end: str | None, category: str | None = None,
           supplier: str | None = None, status: str | None = None, currency: str | None = None) -> tuple[str, list]:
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
    if currency:
        parts.append("currency = ?"); args.append(currency)
    return (" WHERE " + " AND ".join(parts)) if parts else "", args


HOME_FIRST = f"currency <> '{HOME}'"   # שורות בשקלים קודם


def total_by_category(con, start=None, end=None, category=None, **_) -> Table:
    w, a = _where(start, end, category)
    rows = con.execute(f"SELECT category, currency, COUNT(*), ROUND(SUM(subtotal),2), ROUND(SUM(total),2) "
                       f"FROM invoices{w} GROUP BY category, currency "
                       f"ORDER BY {HOME_FIRST}, SUM(total) DESC", a).fetchall()
    return Table("הוצאות לפי קטגוריה", ["קטגוריה", "מטבע", "חשבוניות", "לפני מע\"מ", "כולל מע\"מ"], rows,
                 *_totals(rows, 4, 1))


def total_by_supplier(con, start=None, end=None, supplier=None, category=None, n=None, **_) -> Table:
    w, a = _where(start, end, category, supplier)
    limit = f" LIMIT {int(n)}" if n else ""
    rows = con.execute(f"SELECT supplier_name, currency, COUNT(*), ROUND(SUM(subtotal),2), ROUND(SUM(total),2) "
                       f"FROM invoices{w} GROUP BY supplier_vat_id, currency "
                       f"ORDER BY {HOME_FIRST}, SUM(total) DESC{limit}", a).fetchall()
    table = Table("הוצאות לפי ספק", ["ספק", "מטבע", "חשבוניות", "לפני מע\"מ", "כולל מע\"מ"], rows)
    if not n:  # לא מסכמים רק חלק מהספקים
        table.total, table.foreign = _totals(rows, 4, 1)
    return table


def monthly_totals(con, start=None, end=None, category=None, supplier=None, **_) -> Table:
    w, a = _where(start, end, category, supplier)
    rows = con.execute(f"SELECT substr(invoice_date,1,7) AS m, currency, COUNT(*), ROUND(SUM(subtotal),2), "
                       f"ROUND(SUM(vat_amount),2), ROUND(SUM(total),2) FROM invoices{w} "
                       f"GROUP BY m, currency ORDER BY m, {HOME_FIRST}", a).fetchall()
    return Table("הוצאות לפי חודש", ["חודש", "מטבע", "חשבוניות", "לפני מע\"מ", "מע\"מ", "כולל מע\"מ"], rows,
                 *_totals(rows, 5, 1))


def list_invoices(con, start=None, end=None, category=None, supplier=None, status=None, **_) -> Table:
    w, a = _where(start, end, category, supplier, status)
    rows = con.execute(f"SELECT invoice_date, supplier_name, invoice_number, category, total, currency, status "
                       f"FROM invoices{w} ORDER BY invoice_date", a).fetchall()
    return Table("חשבוניות", ["תאריך", "ספק", "מספר", "קטגוריה", "סכום", "מטבע", "סטטוס"], rows,
                 *_totals(rows, 4, 5), total_col=4)


def list_issues(con, start=None, end=None, **_) -> Table:
    """רק מה שעוד מחכה לבדיקה. חשבונית שאושרה ידנית כבר לא ברשימה (האישור וההערה נשמרים במסד)."""
    w, a = _where(start, end, status="needs_review")
    w = w.replace("invoice_date", "i.invoice_date").replace("status", "i.status")
    rows = con.execute(f"SELECT i.invoice_date, i.supplier_name, i.invoice_number, s.message "
                       f"FROM issues s JOIN invoices i USING(file){w} ORDER BY i.invoice_date", a).fetchall()
    return Table("חשבוניות שדורשות בדיקה", ["תאריך", "ספק", "מספר", "הבעיה"], rows)


def vat_total(con, start=None, end=None, **_) -> Table:
    w, a = _where(start, end, currency=HOME)  # מע"מ תשומות הוא רק מחשבוניות בשקלים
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
