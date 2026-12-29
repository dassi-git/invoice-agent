"""דוח Excel חודשי.  הרצה:  .venv/Scripts/python scripts/report.py 2026-11"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from invoice_agent import db  # noqa: E402
from invoice_agent.pipeline import DB_PATH  # noqa: E402
from invoice_agent.report import monthly_report  # noqa: E402

print(monthly_report(db.connect(DB_PATH), sys.argv[1], ROOT / "reports"))
