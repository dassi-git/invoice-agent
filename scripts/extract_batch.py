"""חילוץ כל החשבוניות שעוד לא חולצו, ב-Batch ובחצי מחיר. אחר כך measure.py או app.py
קוראים אותן מהמטמון בלי לשלם שוב.

הרצה:  .venv/Scripts/python scripts/extract_batch.py [קבצים...]
בלי קבצים: כל חשבוניות הדמה. אם הסקריפט נעצר באמצע, הרצה חוזרת ממשיכה את אותו Batch.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from config import AVG_COST_PER_INVOICE  # noqa: E402
from invoice_agent.batch import BATCH_DISCOUNT, build_requests, collect, save_pending, submit, wait  # noqa: E402

PENDING = ROOT / "data" / "pending_batch.json"


def main() -> None:
    if PENDING.exists():
        batch_id = json.loads(PENDING.read_text(encoding="utf-8"))["batch_id"]
        print(f"ממשיך Batch קיים: {batch_id}")
    else:
        files = [Path(a) for a in sys.argv[1:]] or sorted((ROOT / "samples").glob("inv_*"))
        n = len(build_requests(files))
        if n == 0:
            print("כל הקבצים כבר חולצו. אין מה לשלוח.")
            return
        print(f"שולח {n} חשבוניות. עלות משוערת: {n * AVG_COST_PER_INVOICE * BATCH_DISCOUNT:.2f} דולר")
        batch_id = submit(files)
        save_pending(batch_id, PENDING)
        print(f"Batch: {batch_id}")
    wait(batch_id)
    res = collect(batch_id)
    PENDING.unlink()
    print(f"נשמרו {len(res.saved)} חשבוניות, עלות בפועל: {res.cost_usd:.2f} דולר")
    for key, why in res.failed.items():
        print(f"  נכשלה ({why}): {key}. ההרצה הרגילה תנסה אותה שוב.")


if __name__ == "__main__":
    main()
