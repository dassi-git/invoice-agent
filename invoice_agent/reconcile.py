"""התאמת בנקים: כל תשלום בדף החשבון מול החשבוניות. קוד בלבד, בלי מודל.

תשלום מותאם לחשבונית כשהסכום זהה עד האגורה, התשלום בא אחרי תאריך החשבונית ועד WINDOW_DAYS ימים,
ושם הספק מופיע בתיאור. אם אין התאמה בשם, מקבלים התאמה לפי סכום ותאריך רק כשיש מועמדת אחת בלבד,
כדי לא לנחש בין שתי חשבוניות באותו סכום.

התוצאה: מה שולם, מה לא שולם, מה שולם פעמיים, ותשלומים שאין להם חשבונית.
"""
import csv
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from .models import Invoice

WINDOW_DAYS = 90
NOISE = {'בע"מ', "בעמ", "ושות'", "חברת", "ה"}


@dataclass
class BankLine:
    when: date
    description: str
    reference: str
    amount: float  # חובה (תשלום שיצא)


@dataclass
class Reconciliation:
    matched: list[tuple[BankLine, str]] = field(default_factory=list)
    double_paid: list[tuple[BankLine, str]] = field(default_factory=list)
    unknown: list[BankLine] = field(default_factory=list)
    unpaid: list[str] = field(default_factory=list)
    paid_otherwise: list[str] = field(default_factory=list)  # קבלה שלא נמצאה בבנק: שולמה במזומן או באשראי
    foreign: list[str] = field(default_factory=list)          # מטבע זר: אי אפשר להשוות סכום בשקלים


def _amount(text: str) -> float:
    return float(text.replace(",", "").replace("₪", "").strip() or 0)


def read_statement(path: Path) -> list[BankLine]:
    """CSV עם העמודות תאריך, תיאור, אסמכתא, חובה, זכות. שורות זכות (כסף שנכנס) לא נבדקות."""
    lines = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            debit = _amount(row.get("חובה") or "")
            if debit > 0:
                when = datetime.strptime(row["תאריך"].strip(), "%d/%m/%Y").date()
                lines.append(BankLine(when, row["תיאור"].strip(), row["אסמכתא"].strip(), debit))
    return lines


def _words(name: str) -> set[str]:
    return {w for w in re.split(r"[\s,.\-]+", name) if len(w) > 1 and w not in NOISE}


def _name_matches(supplier: str, description: str) -> bool:
    """לפחות שתי מילים משם הספק בתיאור (או המילה היחידה שבשם), כי "מוניות" לבד מתאים לשני ספקים."""
    words = _words(supplier)
    found = sum(1 for w in words if w in description)
    return found >= min(2, len(words))


def reconcile(invoices: dict[str, Invoice], lines: list[BankLine]) -> Reconciliation:
    res = Reconciliation()
    debts: dict[str, Invoice] = {}
    seen = set()
    for name in sorted(invoices):
        inv = invoices[name]
        key = (inv.supplier_vat_id.strip(), inv.invoice_number.strip())
        if key in seen:  # חשבונית כפולה היא אותו חוב, לא חוב נוסף
            continue
        seen.add(key)
        if inv.currency.upper() != "ILS":
            res.foreign.append(name)
        else:
            debts[name] = inv

    paid: dict[str, BankLine] = {}
    for line in sorted(lines, key=lambda x: (x.when, x.reference)):
        candidates = [
            n for n, inv in debts.items()
            if abs(inv.total - line.amount) < 0.005
            and date.fromisoformat(inv.invoice_date) <= line.when <= date.fromisoformat(inv.invoice_date) + timedelta(WINDOW_DAYS)
        ]
        by_name = [n for n in candidates if _name_matches(debts[n].supplier_name, line.description)]
        open_by_name = [n for n in by_name if n not in paid]
        open_any = [n for n in candidates if n not in paid]
        if open_by_name:
            choice = min(open_by_name, key=lambda n: line.when - date.fromisoformat(debts[n].invoice_date))
        elif not by_name and len(open_any) == 1:
            choice = open_any[0]
        elif by_name:  # כל החשבוניות של הספק בסכום הזה כבר שולמו: תשלום כפול
            res.double_paid.append((line, by_name[0]))
            continue
        else:
            res.unknown.append(line)
            continue
        paid[choice] = line
        res.matched.append((line, choice))

    for name, inv in debts.items():
        if name not in paid:
            (res.paid_otherwise if inv.document_type == "קבלה" else res.unpaid).append(name)
    return res
