"""בדיקת החשבון בחשבונית אחת. קוד בלבד, בלי מודל: כאן אין מקום לניחוש."""
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import ALLOCATION_THRESHOLDS, VAT_RATE  # noqa: E402

from .models import Invoice  # noqa: E402

TOLERANCE = 0.01  # אגורה אחת, בגלל עיגול


@dataclass
class Issue:
    code: str      # math_mismatch / wrong_vat_rate / invalid_vat_id / bad_date / missing_allocation_number /
                   # duplicate / amount_outlier
    message: str   # הסבר בעברית למי שבודקת


def _close(a: float, b: float, tol: float = TOLERANCE) -> bool:
    return abs(a - b) <= tol + 1e-9


def valid_israeli_id(number: str) -> bool:
    """ספרת ביקורת של מספר עוסק / ח.פ / ת.ז (9 ספרות): כל ספרה במקום זוגי מוכפלת ב-2,
    סכום הספרות של התוצאות מתחלק ב-10. תופס ספרה אחת שגויה ורוב ההחלפות של ספרות סמוכות,
    כלומר בדיוק את הטעויות של סריקה או הקלדה."""
    digits = number.strip().zfill(9)
    if len(digits) != 9 or not digits.isdigit():
        return False
    total = 0
    for i, ch in enumerate(digits):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def allocation_threshold(when: date) -> float | None:
    """הסף שהיה בתוקף ביום החשבונית, או None אם החובה עוד לא חלה."""
    current = None
    for start, amount in ALLOCATION_THRESHOLDS:
        if when >= date.fromisoformat(start):
            current = amount
    return current


def check_allocation(inv: Invoice, when: date) -> list[Issue]:
    """חשבונית מס בשקלים מעל הסף בלי מספר הקצאה: המע"מ שבה לא יוכר לקיזוז.
    קבלה (למשל מעוסק פטור) ומטבע זר לא כוללים מע"מ לקיזוז, ולכן הכלל לא חל עליהם."""
    threshold = allocation_threshold(when)
    if (threshold is None or inv.currency.upper() != "ILS" or inv.document_type == "קבלה"
            or inv.subtotal <= threshold or (inv.allocation_number or "").strip()):
        return []
    return [Issue("missing_allocation_number",
                  f"אין מספר הקצאה, והסכום {inv.subtotal:,.2f} מעל הסף ({threshold:,} ₪): "
                  f"מע\"מ {inv.vat_amount:,.2f} לא יוכר לקיזוז")]


def check_fields(inv: Invoice, today: date | None = None) -> list[Issue]:
    """שדות שאפשר לבדוק בלי חשבון: מספר עוסק ותאריך."""
    issues = []
    # לספק מחו"ל (מטבע זר) אין מספר עוסק ישראלי, ולכן הבדיקה רק בשקלים
    if inv.currency.upper() == "ILS" and not valid_israeli_id(inv.supplier_vat_id):
        issues.append(Issue("invalid_vat_id",
                            f"מספר העוסק {inv.supplier_vat_id} לא עובר בדיקת ספרת ביקורת: "
                            f"כנראה ספרה שגויה במסמך או בקריאה"))
    try:
        when = date.fromisoformat(inv.invoice_date)
    except ValueError:
        issues.append(Issue("bad_date", f"תאריך לא תקין: {inv.invoice_date}"))
    else:
        if when > (today or date.today()):
            issues.append(Issue("bad_date", f"תאריך עתידי: {when:%d/%m/%Y}"))
        issues += check_allocation(inv, when)
    return issues


def check_math(inv: Invoice) -> list[Issue]:
    issues = []
    for i, line in enumerate(inv.line_items, 1):
        if not _close(line.quantity * line.unit_price, line.total, 0.02):
            issues.append(Issue("math_mismatch",
                                f"שורה {i}: {line.quantity:g} × {line.unit_price:,.2f} אינו {line.total:,.2f}"))
    lines_sum = sum(l.total for l in inv.line_items)
    if not _close(lines_sum, inv.subtotal):
        issues.append(Issue("math_mismatch", f"סכום השורות {lines_sum:,.2f} שונה מהסכום לפני מע\"מ {inv.subtotal:,.2f}"))
    if not _close(inv.subtotal + inv.vat_amount, inv.total):
        issues.append(Issue("math_mismatch",
                            f"{inv.subtotal:,.2f} + מע\"מ {inv.vat_amount:,.2f} = {inv.subtotal + inv.vat_amount:,.2f}, "
                            f"אבל מודפס סה\"כ {inv.total:,.2f}"))
    # מע"מ ישראלי נבדק רק בחשבונית בשקלים. קבלה (למשל מעוסק פטור) וחשבונית מספק
    # מחו"ל במטבע זר לא אמורות לכלול מע"מ, ולכן הכלל לא חל עליהן.
    expected_vat = round(inv.subtotal * VAT_RATE, 2)
    vat_applies = inv.currency.upper() == "ILS" and inv.document_type != "קבלה"
    if vat_applies and not _close(inv.vat_amount, expected_vat):
        rate = inv.vat_amount / inv.subtotal * 100 if inv.subtotal else 0
        issues.append(Issue("wrong_vat_rate",
                            f"מע\"מ {inv.vat_amount:,.2f} (כ-{rate:.0f}%), צפוי {expected_vat:,.2f} לפי {VAT_RATE:.0%}"))
    return issues
