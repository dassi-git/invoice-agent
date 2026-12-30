"""התאמת בנקים מהשורה: דף חשבון (CSV) מול החשבוניות שבמסד.

הרצה:  .venv/Scripts/python scripts/reconcile.py [bank.csv]
בלי קובץ: דף הבנק לדוגמה. קודם צריך להריץ את התהליך (app.py או measure.py), כדי שיהיו חשבוניות במסד.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from invoice_agent import db  # noqa: E402
from invoice_agent.pipeline import DB_PATH  # noqa: E402
from invoice_agent.reconcile import read_statement, reconcile  # noqa: E402


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "bank_statement.csv"
    invoices = db.load_all(db.connect(DB_PATH))
    r = reconcile(invoices, read_statement(path))
    print(f"הותאמו {len(r.matched)} תשלומים לחשבוניות.")
    for f in r.unpaid:
        i = invoices[f]
        print(f"  לא שולמה: {i.supplier_name} {i.invoice_number} ({i.invoice_date}), {i.total:,.2f} ₪ [{f}]")
    for line, f in r.double_paid:
        print(f"  שולמה פעמיים: {invoices[f].supplier_name} {invoices[f].invoice_number}, "
              f"שוב ב-{line.when:%d/%m/%Y} ({line.amount:,.2f} ₪, אסמכתא {line.reference})")
    for line in r.unknown:
        print(f"  תשלום בלי חשבונית: {line.when:%d/%m/%Y} {line.description} {line.amount:,.2f} ₪ (אסמכתא {line.reference})")
    for f in r.foreign:
        print(f"  לא נבדקה (מטבע זר): {invoices[f].supplier_name} [{f}]")
    for f in r.paid_otherwise:
        print(f"  קבלה שלא נמצאה בבנק (מזומן או אשראי): {invoices[f].supplier_name} [{f}]")


if __name__ == "__main__":
    main()
