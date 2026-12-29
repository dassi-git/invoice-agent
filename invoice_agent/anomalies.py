"""חריגות שנראות רק כשמסתכלים על כמה חשבוניות יחד."""
from statistics import median

from .models import Invoice
from .validate import Issue

# סכום שגדול פי 8 ויותר מהחציון של אותו ספק.
# הסף נבחר לפי מדידה: בסט הדמה הראשון חשבוניות תקינות הגיעו עד פי 5.2 (מוניות:
# נסיעה אחת מול כמה נסיעות), ופי 3 סימן 3 חשבוניות תקינות. בסט הנוכחי התקינות
# מגיעות עד פי 4.4 והחריגה היא פי 12.1. בארגון אמיתי מכיילים לפי ההיסטוריה של כל ספק.
OUTLIER_FACTOR = 8.0
MIN_HISTORY = 2        # צריך לפחות 2 חשבוניות קודמות של הספק כדי להשוות


def find_duplicates(invoices: dict[str, Invoice]) -> dict[str, list[Issue]]:
    """אותו ספק (לפי ח.פ) ואותו מספר חשבונית = אותה חשבונית שהגיעה פעמיים."""
    seen: dict[tuple[str, str], str] = {}
    out: dict[str, list[Issue]] = {}
    for name, inv in invoices.items():
        key = (inv.supplier_vat_id.strip(), inv.invoice_number.strip())
        if key in seen:
            out.setdefault(name, []).append(
                Issue("duplicate", f"כפולה של {seen[key]}: אותו ספק ואותו מספר חשבונית ({key[1]})"))
        else:
            seen[key] = name
    return out


def find_outliers(invoices: dict[str, Invoice]) -> dict[str, list[Issue]]:
    by_supplier: dict[str, list[tuple[str, float]]] = {}
    for name, inv in invoices.items():
        by_supplier.setdefault(inv.supplier_vat_id, []).append((name, inv.subtotal))
    out: dict[str, list[Issue]] = {}
    for rows in by_supplier.values():
        for name, amount in rows:
            others = [a for n, a in rows if n != name]
            if len(others) < MIN_HISTORY:
                continue
            typical = median(others)
            if typical > 0 and amount >= OUTLIER_FACTOR * typical:
                out.setdefault(name, []).append(
                    Issue("amount_outlier", f"סכום {amount:,.2f} גבוה פי {amount / typical:.1f} מהרגיל לספק ({typical:,.2f})"))
    return out
