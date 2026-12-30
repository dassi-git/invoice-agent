"""ממשק ווב: העלאת חשבוניות, בדיקה, דוח חודשי ושאלות בעברית.

הרצה:  .venv/Scripts/python app.py   ואז לפתוח את הכתובת שמודפסת.
"""
import shutil
from pathlib import Path

import gradio as gr

from invoice_agent import db
from invoice_agent.ask import ask
from invoice_agent.pipeline import DB_PATH, ROOT, estimate, run
from invoice_agent.queries import Table, list_invoices, list_issues
from invoice_agent.reconcile import read_statement, reconcile
from invoice_agent.report import monthly_report

UPLOADS = ROOT / "data" / "uploads"
SAMPLES = ROOT / "samples"
# Gradio מציג טבלאות משמאל לימין, ולכן הופכים את כל הטבלה יחד (כותרות ושורות),
# אחרת הכותרות והעמודות לא מתיישרות. נבדק בצילום מסך.
RTL = ("body, .gradio-container { direction: rtl; text-align: right; } "
       ".table-wrap, .table-wrap table, .virtual-table-viewport { direction: rtl !important; } "
       ".table-wrap th, .table-wrap .body-cell, .table-wrap .body-cell * { text-align: right !important; } "
       ".options, .option-list, .option-list li, textarea { direction: rtl !important; text-align: right !important; }")
STATUS = {"ok": "תקין", "needs_review": "לבדיקה", "approved": "אושר ידנית"}


def _cell(v):
    if isinstance(v, float):
        return f"{v:,.2f}"  # 247.80 ולא 247.8
    return STATUS.get(v, v)


def _rows(t: Table) -> list[list]:
    return [[_cell(v) for v in r] for r in t.rows]


def _stage(files: list[str] | None, use_samples: bool) -> list[Path]:
    paths = []
    if use_samples:
        paths += sorted(p for p in SAMPLES.glob("inv_*"))
    if files:
        UPLOADS.mkdir(parents=True, exist_ok=True)
        for f in files:
            dest = UPLOADS / Path(f).name
            shutil.copy(f, dest)
            paths.append(dest)
    return paths


def on_estimate(files, use_samples):
    paths = _stage(files, use_samples)
    if not paths:
        return "לא נבחרו קבצים."
    new, cost = estimate(paths)
    return (f"נבחרו {len(paths)} קבצים. {new} חדשים יישלחו לחילוץ, "
            f"עלות משוערת: {cost:.2f} דולר. השאר כבר חולצו בעבר ולא יעלו כסף.")


def on_run(files, use_samples):
    paths = _stage(files, use_samples)
    if not paths:
        raise gr.Error("לא נבחרו קבצים")
    res = run(paths)
    con = db.connect(DB_PATH)
    flagged = sum(1 for v in res.issues.values() if v)
    msg = (f"עובדו {len(res.invoices)} חשבוניות, {flagged} סומנו לבדיקה.\n"
           f"נשלחו לחילוץ: {res.api_calls} קבצים, עלות בפועל: {res.cost_usd:.2f} דולר.")
    if res.errors:
        msg += "\nנכשלו: " + "; ".join(f"{k}: {v}" for k, v in res.errors.items())
    return (msg, _rows(list_invoices(con)), _rows(list_issues(con)),
            gr.update(choices=_pending(con), value=None))


def _pending(con) -> list[tuple[str, str]]:
    return [(label, file) for file, label in db.pending(con)]


def on_load():
    con = db.connect(DB_PATH)
    return _rows(list_invoices(con)), _rows(list_issues(con)), gr.update(choices=_pending(con), value=None)


def on_approve(file, note):
    if not file:
        raise gr.Error("בחרי חשבונית מהרשימה")
    con = db.connect(DB_PATH)
    try:
        db.approve(con, file, note)
    except ValueError as e:
        raise gr.Error(str(e)) from None
    return (f"החשבונית {file} אושרה, וההערה נשמרה.", _rows(list_invoices(con)), _rows(list_issues(con)),
            gr.update(choices=_pending(con), value=None), "")


def on_reconcile(statement, use_sample):
    path = Path(statement) if statement else (SAMPLES / "bank_statement.csv" if use_sample else None)
    if path is None:
        raise gr.Error("בחרי קובץ CSV מהבנק, או סמני את דף הבנק לדוגמה")
    invoices = db.load_all(db.connect(DB_PATH))
    if not invoices:
        raise gr.Error("אין חשבוניות במסד. קודם עיבוד בלשונית החשבוניות")
    try:
        r = reconcile(invoices, read_statement(path))
    except (KeyError, ValueError) as e:
        raise gr.Error(f"הקובץ לא בפורמט הצפוי (תאריך, תיאור, אסמכתא, חובה, זכות): {e}") from None

    def row(f):
        i = invoices[f]
        return [i.invoice_date, i.supplier_name, i.invoice_number, f"{i.total:,.2f}"]
    summary = (f"הותאמו {len(r.matched)} תשלומים לחשבוניות. לא שולמו: {len(r.unpaid)}, "
               f"שולמו פעמיים: {len(r.double_paid)}, תשלומים בלי חשבונית: {len(r.unknown)}.")
    if r.foreign or r.paid_otherwise:
        summary += (f"\nלא נבדקו: {len(r.foreign)} במטבע זר, ו-{len(r.paid_otherwise)} קבלות"
                    " שלא נמצאו בבנק (כנראה מזומן או אשראי).")
    return (summary,
            [row(f) for f in r.unpaid],
            [row(f) + [f"{l.when:%d/%m/%Y}", l.reference] for l, f in r.double_paid],
            [[f"{l.when:%d/%m/%Y}", l.description, f"{l.amount:,.2f}", l.reference] for l in r.unknown],
            [[f"{l.when:%d/%m/%Y}", l.description, f"{l.amount:,.2f}", invoices[f].supplier_name,
              invoices[f].invoice_number] for l, f in r.matched])


def on_report(month):
    try:
        path = monthly_report(db.connect(DB_PATH), month.strip(), ROOT / "reports")
    except ValueError:
        raise gr.Error("חודש בפורמט YYYY-MM, למשל 2026-11") from None
    return str(path)


def on_ask(question):
    if not question.strip():
        raise gr.Error("כתבי שאלה")
    a = ask(question, db.connect(DB_PATH))
    total = a.table.total_text() if a.table else ""
    info = f"הבנתי: {a.plan.understood_as}\nפונקציה: {a.plan.query}\nעלות השאלה: {a.cost_usd:.3f} דולר"
    if a.table is None:
        return info, [], ""
    return info, gr.update(value=_rows(a.table), headers=a.table.columns), total


with gr.Blocks(title="סוכן חשבוניות") as demo:
    gr.Markdown("# סוכן חשבוניות והוצאות\nחילוץ נתונים מחשבוניות, בדיקת סכומים ומע\"מ, זיהוי כפולות וחריגות, "
                "מספר הקצאה, התאמת בנקים, דוח חודשי ושאלות בעברית.")
    with gr.Tab("חשבוניות"):
        files = gr.File(label="חשבוניות (PDF או תמונה)", file_count="multiple", file_types=[".pdf", ".png", ".jpg", ".jpeg"])
        use_samples = gr.Checkbox(value=True, label=f"לכלול את {len(list(SAMPLES.glob('inv_*')))} חשבוניות הדמה")
        with gr.Row():
            est_btn = gr.Button("הערכת עלות")
            run_btn = gr.Button("עיבוד", variant="primary")
        status = gr.Textbox(label="מצב", lines=2)
        invoices = gr.Dataframe(headers=["תאריך", "ספק", "מספר", "קטגוריה", "סכום", "מטבע", "סטטוס"], label="כל החשבוניות")
        issues = gr.Dataframe(headers=["תאריך", "ספק", "מספר", "הבעיה"], label="לבדיקה")
        with gr.Accordion("אישור ידני: אחרי שבדקת חשבונית שסומנה ומצאת שהיא בסדר", open=False):
            with gr.Row():
                to_review = gr.Dropdown(label="חשבונית", choices=_pending(db.connect(DB_PATH)), scale=2)
                note = gr.Textbox(label="למה היא בסדר (חובה)", placeholder="למשל: הספק שלח חשבונית מתקנת", scale=3)
            approve_btn = gr.Button("אישור")
        est_btn.click(on_estimate, [files, use_samples], status)
        run_btn.click(on_run, [files, use_samples], [status, invoices, issues, to_review])
        approve_btn.click(on_approve, [to_review, note], [status, invoices, issues, to_review, note])
        # בפתיחת הדף מציגים את מה שכבר במסד, בלי לחכות להרצה
        demo.load(on_load, None, [invoices, issues, to_review])
    with gr.Tab("דוח חודשי"):
        month = gr.Textbox(label="חודש (YYYY-MM)", value="2026-11")
        report_btn = gr.Button("הפקת דוח Excel", variant="primary")
        report_file = gr.File(label="הדוח")
        report_btn.click(on_report, month, report_file)
    with gr.Tab("התאמת בנקים"):
        statement = gr.File(label="דף חשבון מהבנק (CSV: תאריך, תיאור, אסמכתא, חובה, זכות)", file_types=[".csv"])
        use_sample_bank = gr.Checkbox(value=True, label="להשתמש בדף הבנק לדוגמה")
        rec_btn = gr.Button("התאמה", variant="primary")
        rec_status = gr.Textbox(label="סיכום", lines=2)
        unpaid = gr.Dataframe(headers=["תאריך", "ספק", "מספר", "סכום"], label="חשבוניות שלא שולמו")
        double_paid = gr.Dataframe(headers=["תאריך", "ספק", "מספר", "סכום", "תשלום נוסף", "אסמכתא"],
                                   label="חשבוניות ששולמו פעמיים")
        unknown = gr.Dataframe(headers=["תאריך", "תיאור", "סכום", "אסמכתא"], label="תשלומים בלי חשבונית")
        with gr.Accordion("כל ההתאמות", open=False):
            matched = gr.Dataframe(headers=["תאריך תשלום", "תיאור בבנק", "סכום", "ספק", "מספר חשבונית"])
        rec_btn.click(on_reconcile, [statement, use_sample_bank], [rec_status, unpaid, double_paid, unknown, matched])
    with gr.Tab("שאלה בעברית"):
        question = gr.Textbox(label="שאלה", placeholder="למשל: כמה הוצאנו על תוכנה ברבעון?")
        ask_btn = gr.Button("שאלה", variant="primary")
        understood = gr.Textbox(label="איך הסוכן הבין", lines=3)
        answer = gr.Dataframe(label="תשובה (חושבה בקוד, לא במודל)")
        answer_total = gr.Markdown(rtl=True)
        ask_btn.click(on_ask, question, [understood, answer, answer_total])
        question.submit(on_ask, question, [understood, answer, answer_total])

if __name__ == "__main__":
    demo.launch(css=RTL)
