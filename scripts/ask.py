"""שאלה בעברית על ההוצאות.  הרצה:  .venv/Scripts/python scripts/ask.py "כמה הוצאנו בנובמבר?" """
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from invoice_agent import db  # noqa: E402
from invoice_agent.ask import ask, format_table  # noqa: E402
from invoice_agent.pipeline import DB_PATH  # noqa: E402

for q in sys.argv[1:]:
    a = ask(q, db.connect(DB_PATH))
    print(f"שאלה: {q}\nהבנתי: {a.plan.understood_as}\nפונקציה: {a.plan.query}"
          f"({a.plan.start_date} עד {a.plan.end_date}, קטגוריה={a.plan.category}, ספק={a.plan.supplier}, n={a.plan.n})")
    print(format_table(a.table) if a.table else "אין פונקציה שעונה על זה.")
    print(f"עלות: ${a.cost_usd:.4f}\n")
