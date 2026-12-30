"""מייצר דף חשבון בנק לדוגמה (CSV, כמו ייצוא מהבנק) שמתאים לחשבוניות הדמה.

כל חשבונית בשקלים שולמה בהעברה או בהוראת קבע כמה ימים אחרי התאריך שלה, חוץ ממקרים שהוכנסו בכוונה:
1. חשבונית שעוד לא שולמה.
2. חשבונית ששולמה פעמיים.
3. תשלום שאין לו חשבונית.
לא נכללים: החשבונית בדולרים (שולמה בכרטיס בחו"ל) והקבלה מעוסק פטור (שולמה במזומן, כתוב עליה).
כפולה של חשבונית היא אותו חוב, ולכן משולמת פעם אחת.

הרצה:  .venv/Scripts/python scripts/make_bank_statement.py
"""
import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
OUT = SAMPLES / "bank_statement.csv"
PLANTED = SAMPLES / "bank_expected.json"
HEADER = ["תאריך", "תיאור", "אסמכתא", "חובה", "זכות"]
EXPORTED = date(2026, 12, 29)  # יום ייצוא הדף: אין בו תשלומים מאוחרים יותר


def short(name: str) -> str:
    return name.replace('בע"מ', "").strip()


def main() -> None:
    rng = random.Random(1212)
    expected = json.loads((SAMPLES / "expected.json").read_text(encoding="utf-8"))
    debts, seen = [], set()
    for e in expected:
        key = (e["supplier_vat_id"], e["invoice_number"])
        if key in seen or e["currency"] != "ILS" or e["document_type"] == "קבלה":
            continue
        seen.add(key)
        debts.append(e)

    unpaid = max((e for e in debts if not e["_planted_issue"]), key=lambda e: e["invoice_date"])
    double = next(e for e in debts if e["category"] == "משרד" and not e["_planted_issue"]
                  and e["invoice_date"] < "2026-12-01")  # כדי ששני התשלומים יהיו לפני יום הייצוא

    rows = []  # (תאריך, תיאור, אסמכתא, חובה, זכות)
    for e in debts:
        if e is unpaid:
            continue
        paid = min(date.fromisoformat(e["invoice_date"]) + timedelta(days=rng.randint(2, 20)), EXPORTED)
        kind = "הוראת קבע" if e["category"] == "שכירות" else rng.choice(["העברה ל", "העברה - ", "תשלום ל"])
        desc = f"{kind} {short(e['supplier_name'])}" if kind == "הוראת קבע" else f"{kind}{short(e['supplier_name'])}"
        rows.append([paid, desc, str(rng.randint(100000, 999999)), e["total"], ""])
        if e is double:  # אותו סכום לאותו ספק, שוב, אחרי שבוע
            rows.append([paid + timedelta(days=7), f"העברה ל{short(e['supplier_name'])}",
                         str(rng.randint(100000, 999999)), e["total"], ""])
    unknown_ref = str(rng.randint(100000, 999999))
    rows.append([date(2026, 11, 17), "העברה לשירותי ניקיון אור", unknown_ref, 850.0, ""])
    rows.append([date(2026, 10, 1), "הפקדה - תרומה", str(rng.randint(100000, 999999)), "", 5000.0])  # זכות: לא נבדק
    rows.sort(key=lambda r: (r[0], r[2]))

    with OUT.open("w", encoding="utf-8-sig", newline="") as f:  # BOM: כדי ש-Excel יציג עברית
        w = csv.writer(f)
        w.writerow(HEADER)
        for d, desc, ref, debit, credit in rows:
            w.writerow([f"{d:%d/%m/%Y}", desc, ref,
                        f"{debit:,.2f}" if debit != "" else "", f"{credit:,.2f}" if credit != "" else ""])
    PLANTED.write_text(json.dumps({
        "unpaid": [unpaid["file"]],
        "double_paid": [double["file"]],
        "unknown_payments": [unknown_ref],
        "foreign": [e["file"] for e in expected if e["currency"] != "ILS"],
        "paid_otherwise": [e["file"] for e in expected if e["document_type"] == "קבלה"],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{OUT.name}: {len(rows)} שורות. לא שולמה: {unpaid['file']}, שולמה פעמיים: {double['file']}")


if __name__ == "__main__":
    main()
