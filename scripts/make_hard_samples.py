"""מוסיף 6 חשבוניות קשות יותר לסט הדמה (inv_31 עד inv_36), בלי לגעת ב-30 הקיימות.

1. חשבונית של שני עמודים: 24 שורות, והסכומים רק בעמוד השני.
2. חשבונית באנגלית, בדולרים, מספק תוכנה מחו"ל, בלי מע"מ.
3. קבלה מעוסק פטור: אין מע"מ, ויש רק "סה"כ לתשלום".
4. סריקה גרועה: רזולוציה נמוכה, אפור, רעש, צל בצד ודחיסת JPEG חזקה.
5. צילום חשוך בזווית, עם עיוות פרספקטיבה.
6. מספר עוסק עם ספרת ביקורת שגויה (שתי ספרות הוחלפו): החשבונית תקינה
   בכל השאר, ורק בדיקת ספרת הביקורת אמורה לתפוס אותה.

כל הספקים בדויים, וכל אחד מופיע פעם אחת, כדי שכלל הסכום החריג לא יופעל עליהם.
הקבצים נוצרים זהים בכל הרצה (invariant ב-PDF וזרע קבוע לרעש), כך שהמטמון לא מתבטל.

הרצה:  .venv/Scripts/python scripts/make_hard_samples.py
"""
import json
import random
import sys
from pathlib import Path

import pypdfium2
from PIL import Image, ImageEnhance, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from config import VAT_RATE  # noqa: E402
from scripts.make_samples import FONT, FONT_BOLD, OUT, draw_pdf, heb, r2  # noqa: E402

FIRST = 31
DUMMY_NOTE = "מסמך דמה לצורכי בדיקה בלבד. הספק והפרטים בדויים."


def make_lines(items: list[tuple[str, float, float]]) -> list[dict]:
    return [{"description": d, "quantity": q, "unit_price": p, "total": r2(q * p)} for d, q, p in items]


def invoice(name, vat_id, number, day, doc_type, category, items, currency="ILS", vat=True) -> dict:
    lines = make_lines(items)
    subtotal = r2(sum(l["total"] for l in lines))
    vat_amount = r2(subtotal * VAT_RATE) if vat else 0.0
    return {"file": None, "supplier_name": name, "supplier_vat_id": vat_id, "invoice_number": number,
            "invoice_date": day, "document_type": doc_type, "line_items": lines, "subtotal": subtotal,
            "vat_amount": vat_amount, "total": r2(subtotal + vat_amount), "currency": currency,
            "allocation_number": None, "category": category, "_planted_issue": None}


# ---------- 1. שני עמודים ----------

MULTI = invoice(
    "המחסן המשרדי בע\"מ", "516240389", "88214", "2026-11-23", "חשבונית מס", "משרד",
    [("נייר A4, קרטון", 3, 92.0), ("נייר A3, חבילה", 1, 38.5), ("עטים כחולים, מארז 50", 2, 74.0),
     ("עטים שחורים, מארז 50", 1, 74.0), ("עפרונות, מארז 24", 1, 22.9), ("מחקים, מארז 10", 1, 12.5),
     ("מחדד שולחני", 2, 18.0), ("מרקרים זוהרים, סט 6", 3, 21.0), ("מרקרים ללוח מחיק, סט 4", 2, 26.5),
     ("ספוג ללוח מחיק", 2, 9.9), ("קלסרים, מארז 10", 2, 58.0), ("שמרדפים, מארז 100", 1, 34.0),
     ("חוצצים צבעוניים", 4, 7.5), ("מהדקים, קופסה", 3, 6.8), ("סיכות שדכן, קופסה", 4, 5.5),
     ("שדכן משרדי", 1, 42.0), ("מספריים", 2, 16.0), ("סרט דביק שקוף", 6, 4.2),
     ("דבק סטיק", 5, 5.9), ("פתקיות דביקות, מארז 12", 2, 31.0), ("מעטפות לבנות, 100 יח'", 1, 45.0),
     ("טונר למדפסת", 2, 318.0), ("סוללות AA, מארז 24", 1, 59.0), ("פח אשפה משרדי", 2, 27.5)],
)


def draw_multipage(inv: dict, path: Path) -> None:
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    w, h = A4
    right = w - 50
    cols = [right, right - 260, right - 330, right - 430]
    per_page = 16
    pages = [inv["line_items"][:per_page], inv["line_items"][per_page:]]
    for p, lines in enumerate(pages, 1):
        c.setFont("ArialBd", 18)
        c.drawRightString(right, h - 60, heb(inv["supplier_name"]))
        c.setFont("Arial", 10)
        c.drawRightString(right, h - 78, heb(f"ע.מ / ח.פ: {inv['supplier_vat_id']}"))
        c.setFont("ArialBd", 15)
        title = f"{inv['document_type']} מספר {inv['invoice_number']}"
        c.drawRightString(right, h - 120, heb(title if p == 1 else f"{title} (המשך)"))
        c.setFont("Arial", 11)
        y, m, d = inv["invoice_date"].split("-")
        c.drawRightString(right, h - 140, heb(f"תאריך: {d}/{m}/{y}"))
        top = h - 185
        c.setFont("ArialBd", 11)
        for x, t in zip(cols, ["תיאור", "כמות", "מחיר ליח'", "סה\"כ"], strict=True):
            c.drawRightString(x, top, heb(t))
        c.line(50, top - 6, right, top - 6)
        c.setFont("Arial", 11)
        yy = top - 24
        for l in lines:
            c.drawRightString(cols[0], yy, heb(l["description"]))
            c.drawRightString(cols[1], yy, f"{l['quantity']:g}")
            c.drawRightString(cols[2], yy, f"{l['unit_price']:,.2f}")
            c.drawRightString(cols[3], yy, f"{l['total']:,.2f}")
            yy -= 20
        c.line(50, yy + 8, right, yy + 8)
        if p == 1:
            c.setFont("Arial", 10)
            c.drawRightString(right, yy - 14, heb("המשך הפריטים והסיכום בעמוד הבא"))
        else:
            for label, val in [("סה\"כ לפני מע\"מ", inv["subtotal"]), (f"מע\"מ {VAT_RATE:.0%}", inv["vat_amount"]),
                               ("סה\"כ לתשלום (₪)", inv["total"])]:
                yy -= 20
                c.setFont("ArialBd" if "לתשלום" in label else "Arial", 12)
                c.drawRightString(cols[2], yy, heb(label))
                c.drawRightString(cols[3], yy, f"{val:,.2f}")
        c.setFont("Arial", 9)
        c.drawCentredString(w / 2, 40, heb(f"עמוד {p} מתוך {len(pages)}"))
        c.drawRightString(right, 60, heb(DUMMY_NOTE))
        c.showPage()
    c.save()


# ---------- 2. אנגלית, דולרים, בלי מע"מ ----------

ENGLISH = invoice(
    "Tallowbrook Software Inc.", "08415527", "TB-2026-1187", "2026-12-03", "אחר", "תוכנה",
    [("Team plan subscription - December 2026 (per seat)", 5, 24.0), ("Additional storage, 100 GB", 1, 10.0),
     ("Priority support add-on", 1, 15.0)],
    currency="USD", vat=False,
)


def draw_english(inv: dict, path: Path) -> None:
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    w, h = A4
    left, right = 50, w - 50
    c.setFont("Helvetica-Bold", 20)
    c.drawString(left, h - 60, inv["supplier_name"])
    c.setFont("Helvetica", 10)
    c.drawString(left, h - 78, "1200 Harbor Street, Suite 4, Portland, OR, USA")
    c.drawString(left, h - 92, f"Company No. {inv['supplier_vat_id']}")
    c.setFont("Helvetica-Bold", 16)
    c.drawRightString(right, h - 60, "INVOICE")
    c.setFont("Helvetica", 10)
    c.drawRightString(right, h - 78, f"Invoice #{inv['invoice_number']}")
    c.drawRightString(right, h - 92, "Invoice date: December 3, 2026")
    c.drawRightString(right, h - 106, "Due date: December 17, 2026")
    c.setFont("Helvetica-Bold", 10)
    c.drawString(left, h - 140, "Bill to:")
    c.setFont("Helvetica", 10)
    c.drawString(left, h - 154, "Demo customer (dummy data)")
    cols = [left, right - 200, right - 110, right]
    top = h - 200
    c.setFont("Helvetica-Bold", 10)
    c.drawString(cols[0], top, "Description")
    for x, t in zip(cols[1:], ["Qty", "Unit price", "Amount"], strict=True):
        c.drawRightString(x, top, t)
    c.line(left, top - 6, right, top - 6)
    c.setFont("Helvetica", 10)
    yy = top - 22
    for l in inv["line_items"]:
        c.drawString(cols[0], yy, l["description"])
        c.drawRightString(cols[1], yy, f"{l['quantity']:g}")
        c.drawRightString(cols[2], yy, f"${l['unit_price']:,.2f}")
        c.drawRightString(cols[3], yy, f"${l['total']:,.2f}")
        yy -= 18
    c.line(left, yy + 6, right, yy + 6)
    for label, val, bold in [("Subtotal", inv["subtotal"], False), ("Tax (0%)", inv["vat_amount"], False),
                             ("Total due (USD)", inv["total"], True)]:
        yy -= 18
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 11)
        c.drawRightString(cols[2], yy, label)
        c.drawRightString(cols[3], yy, f"${val:,.2f}")
    c.setFont("Helvetica", 9)
    c.drawString(left, 80, "Paid by credit card. No sales tax charged for customers outside the US.")
    c.drawString(left, 60, "Dummy document for testing only. The supplier and all details are invented.")
    c.save()


# ---------- 3. קבלה מעוסק פטור ----------

RECEIPT = invoice(
    "המאפייה של חני", "034518829", "0412", "2026-11-18", "קבלה", "ספקים",
    [("עוגת שמרים גדולה", 2, 65.0), ("מגש עוגיות", 1, 90.0)],
    vat=False,
)


def draw_receipt(inv: dict, path: Path) -> None:
    c = canvas.Canvas(str(path), pagesize=(A4[0], A4[1] / 2), invariant=1)
    w, h = A4[0], A4[1] / 2
    right = w - 50
    c.setFont("ArialBd", 17)
    c.drawRightString(right, h - 50, heb(inv["supplier_name"]))
    c.setFont("Arial", 10)
    c.drawRightString(right, h - 68, heb(f"עוסק פטור מס' {inv['supplier_vat_id']}"))
    c.setFont("ArialBd", 14)
    c.drawRightString(right, h - 100, heb(f"קבלה מס' {inv['invoice_number']}"))
    c.setFont("Arial", 11)
    y, m, d = inv["invoice_date"].split("-")
    c.drawRightString(right, h - 118, heb(f"תאריך: {d}/{m}/{y}"))
    yy = h - 150
    for l in inv["line_items"]:
        c.drawRightString(right, yy, heb(f"{l['description']} - {l['quantity']:g} × {l['unit_price']:,.2f}"))
        c.drawString(60, yy, f"{l['total']:,.2f}")
        yy -= 18
    c.line(50, yy + 8, right, yy + 8)
    c.setFont("ArialBd", 12)
    c.drawRightString(right, yy - 12, heb("סה\"כ לתשלום"))
    c.drawString(60, yy - 12, f"{inv['total']:,.2f}")
    c.setFont("Arial", 10)
    c.drawRightString(right, yy - 36, heb("עוסק פטור - לא נגבה מע\"מ. התקבל במזומן."))
    c.setFont("Arial", 8)
    c.drawRightString(right, 25, heb(DUMMY_NOTE))
    c.save()


# ---------- 4 + 5. חשבוניות רגילות, אבל בתמונה גרועה ----------

SCAN = invoice(
    "כלי כתיבה המרכז בע\"מ", "515873909", "30517", "2026-10-14", "חשבונית מס", "משרד",
    [("עטים כחולים, מארז 50", 1, 75.0), ("מחברות A4, 10 יח'", 2, 48.0), ("מרקרים, סט 12", 1, 39.0)],
)

DIM = invoice(
    "מוניות העיר הלבנה", "038264917", "7741", "2026-12-08", "חשבונית מס/קבלה", "נסיעות",
    [("נסיעה לכנס בתל אביב", 1, 210.0), ("המתנה, חצי שעה", 1, 40.0)],
)


# ---------- 6. ספרת ביקורת שגויה ----------

# המספר הנכון 515429389; כאן הוחלפו שתי ספרות סמוכות (42 -> 24), טעות הקלדה נפוצה.
BAD_ID = invoice(
    "הדפסות אקספרס בע\"מ", "515249389", "4471", "2026-11-09", "חשבונית מס", "משרד",
    [("הדפסת חוברות, 50 יח'", 1, 385.0), ("כריכה ספירלית", 50, 3.2)],
)
BAD_ID["_planted_issue"] = "invalid_vat_id"


def render(pdf: Path, scale: float) -> Image.Image:
    return pypdfium2.PdfDocument(str(pdf))[0].render(scale=scale).to_pil().convert("RGB")


def noise(size: tuple[int, int], rng: random.Random) -> Image.Image:
    return Image.frombytes("L", size, rng.randbytes(size[0] * size[1]))


def bad_scan(pdf: Path, out: Path, rng: random.Random) -> None:
    """סורק ישן: רזולוציה נמוכה, אפור, קצת עקום, רעש, צל בשוליים ו-JPEG דחוס."""
    img = render(pdf, 1.0).convert("L")
    img = img.rotate(1.8, expand=True, fillcolor=235, resample=Image.BICUBIC)
    img = ImageEnhance.Contrast(img).enhance(0.6)
    img = Image.blend(img, noise(img.size, rng), 0.18)
    shadow = Image.linear_gradient("L").rotate(90, expand=True).resize(img.size)  # כהה בצד שמאל
    img = Image.composite(img, Image.new("L", img.size, 60), shadow.point(lambda v: min(255, v * 3)))
    img.save(out, "JPEG", quality=18)


def dim_photo(pdf: Path, out: Path, rng: random.Random) -> None:
    """צילום בטלפון בחדר חשוך: זווית, פרספקטיבה, תאורה חלשה וטשטוש."""
    page = render(pdf, 2.0)
    w, h = page.size
    bg = Image.new("RGB", (int(w * 1.25), int(h * 1.2)), (70, 62, 55))
    bg.paste(page.rotate(-7, expand=True, fillcolor=(70, 62, 55)), (int(w * 0.08), int(h * 0.05)))
    W, H = bg.size
    # פרספקטיבה: הצד העליון רחוק יותר מהמצלמה
    quad = (W * 0.06, 0, -W * 0.02, H, W * 1.02, H, W * 0.94, 0)
    img = bg.transform(bg.size, Image.QUAD, quad, resample=Image.BICUBIC, fillcolor=(70, 62, 55))
    img = ImageEnhance.Brightness(img).enhance(0.5)
    img = ImageEnhance.Color(img).enhance(0.7)
    img = Image.blend(img, noise(img.size, rng).convert("RGB"), 0.06)
    img = img.filter(ImageFilter.GaussianBlur(1.2)).resize((W * 3 // 5, H * 3 // 5))
    img.save(out, "JPEG", quality=55)


def main() -> None:
    pdfmetrics.registerFont(TTFont("Arial", FONT))
    pdfmetrics.registerFont(TTFont("ArialBd", FONT_BOLD))
    rng = random.Random(3131)
    path = OUT / "expected.json"
    expected = [e for e in json.loads(path.read_text(encoding="utf-8"))
                if int(e["file"][4:6]) < FIRST]  # הרצה חוזרת מחליפה רק את החשבוניות הקשות
    for old in OUT.glob("inv_*"):
        if int(old.stem[4:6]) >= FIRST:
            old.unlink()

    plan = [(MULTI, "pdf_2_pages"), (ENGLISH, "pdf_english_usd"), (RECEIPT, "pdf_receipt_exempt"),
            (SCAN, "bad_scan"), (DIM, "dim_photo"), (BAD_ID, "pdf_invalid_vat_id")]
    for i, (inv, kind) in enumerate(plan, start=FIRST):
        base = OUT / f"inv_{i:02d}"
        pdf = base.with_suffix(".pdf")
        if kind == "pdf_2_pages":
            draw_multipage(inv, pdf)
        elif kind == "pdf_english_usd":
            draw_english(inv, pdf)
        elif kind == "pdf_receipt_exempt":
            draw_receipt(inv, pdf)
        elif kind == "pdf_invalid_vat_id":
            draw_pdf(inv, pdf)
        else:
            draw_pdf(inv, pdf)
            jpg = base.with_suffix(".jpg")
            (bad_scan if kind == "bad_scan" else dim_photo)(pdf, jpg, rng)
            pdf.unlink()
            pdf = jpg
        inv = dict(inv, file=pdf.name, _file_kind=kind)
        expected.append(inv)
        print(f"  {inv['file']}: {kind}")

    path.write_text(json.dumps(expected, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"expected.json: {len(expected)} חשבוניות")


if __name__ == "__main__":
    main()
