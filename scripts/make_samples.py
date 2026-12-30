"""מייצר חשבוניות דמה בעברית (PDF ותמונות) וקובץ תשובות נכונות.

כל הספקים והמספרים בדויים. בכוונה יש מקרים בעייתיים, כדי לבדוק
שהסוכן תופס אותם: חשבונית כפולה, חשבון שלא מסתדר, מע"מ שגוי,
סכום חריג לספק, ושתי תמונות "מצולמות" בזווית ובטשטוש.

הרצה:  .venv/Scripts/python scripts/make_samples.py
"""
import json
import math
import random
import sys
from datetime import date
from pathlib import Path
from statistics import median

import pypdfium2
from bidi.algorithm import get_display
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from config import VAT_RATE  # noqa: E402
from invoice_agent.validate import allocation_threshold  # noqa: E402

OUT = ROOT / "samples"
FONT = "C:/Windows/Fonts/arial.ttf"
FONT_BOLD = "C:/Windows/Fonts/arialbd.ttf"

# ספקים בדויים: שם, ח.פ, קטגוריה (לבדיקה בשלב הסיווג), פריטים אפשריים ומחיר בסיס
SUPPLIERS = [
    ("אופיס פלוס בע\"מ", "514238765", "משרד", [("נייר A4, קרטון", 95), ("טונר למדפסת", 320), ("קלסרים, מארז 10", 60)]),
    ("ענן נתונים פתרונות תוכנה בע\"מ", "515602340", "תוכנה", [("מנוי חודשי למערכת הנהלת חשבונות", 450), ("רישיון משתמש נוסף", 120)]),
    ("נכסי הגבעה בע\"מ", "513377903", "שכירות", [("שכירות משרד, חודש", 6500), ("דמי ניהול", 480)]),
    ("קפה ומאפה השכונה", "036912459", "ספקים", [("כיבוד לישיבה", 180), ("מגש מאפים", 240)]),
    ("מוניות הדרך", "039451273", "נסיעות", [("נסיעה לפגישת לקוח", 85), ("נסיעה לבנק", 60)]),
    ("טכנו שירות מחשבים", "037745122", "ספקים", [("תיקון מחשב נייד", 350), ("החלפת מקלדת", 220), ("שעת טכנאי", 250)]),
    ("דפוס הצבע בע\"מ", "516018272", "משרד", [("כרטיסי ביקור, 500 יח'", 280), ("מעטפות ממותגות", 190)]),
    ("קשר תקשורת בע\"מ", "512954363", "תוכנה", [("חבילת אינטרנט עסקית", 290), ("קו טלפון נוסף", 45)]),
]

MONTHS = [(2026, 9), (2026, 10), (2026, 11), (2026, 12)]


def r2(x: float) -> float:
    return round(x + 1e-9, 2)


def heb(text: str) -> str:
    return get_display(text)


def build_invoice(rng: random.Random, n: int, supplier, month) -> dict:
    name, vat_id, category, items = supplier
    chosen = rng.sample(items, k=rng.randint(1, len(items)))
    lines = []
    for desc, base in chosen:
        qty = 1 if base > 1000 else rng.choice([1, 1, 1, 2, 3])  # שכירות: תמיד חודש אחד
        unit = r2(base * rng.uniform(0.9, 1.1))
        lines.append({"description": desc, "quantity": qty, "unit_price": unit, "total": r2(qty * unit)})
    subtotal = r2(sum(l["total"] for l in lines))
    vat = r2(subtotal * VAT_RATE)
    year, mon = month
    return {
        "file": None,
        "supplier_name": name,
        "supplier_vat_id": vat_id,
        "invoice_number": str(rng.randint(10000, 99999)),
        "invoice_date": f"{year}-{mon:02d}-{rng.randint(1, 28):02d}",
        "document_type": rng.choice(["חשבונית מס", "חשבונית מס/קבלה"]),
        "line_items": lines,
        "subtotal": subtotal,
        "vat_amount": vat,
        "total": r2(subtotal + vat),
        "currency": "ILS",
        "allocation_number": None,
        "category": category,
        "_planted_issue": None,
    }


def draw_pdf(inv: dict, path: Path) -> None:
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)  # אותו קובץ בכל הרצה
    w, h = A4
    right = w - 50
    c.setFont("ArialBd", 18)
    c.drawRightString(right, h - 60, heb(inv["supplier_name"]))
    c.setFont("Arial", 10)
    c.drawRightString(right, h - 78, heb(f"ע.מ / ח.פ: {inv['supplier_vat_id']}"))
    c.setFont("ArialBd", 15)
    c.drawRightString(right, h - 120, heb(f"{inv['document_type']} מספר {inv['invoice_number']}"))
    c.setFont("Arial", 11)
    y, m, d = inv["invoice_date"].split("-")
    c.drawRightString(right, h - 140, heb(f"תאריך: {d}/{m}/{y}"))
    if inv.get("allocation_number"):
        c.drawRightString(right, h - 156, heb(f"מספר הקצאה: {inv['allocation_number']}"))

    # טבלת פריטים: מימין לשמאל - תיאור, כמות, מחיר ליחידה, סה"כ
    cols = [right, right - 260, right - 330, right - 430]
    top = h - 185
    c.setFont("ArialBd", 11)
    for x, title in zip(cols, ["תיאור", "כמות", "מחיר ליח'", "סה\"כ"], strict=True):
        c.drawRightString(x, top, heb(title))
    c.line(50, top - 6, right, top - 6)
    c.setFont("Arial", 11)
    yy = top - 24
    for l in inv["line_items"]:
        c.drawRightString(cols[0], yy, heb(l["description"]))
        c.drawRightString(cols[1], yy, f"{l['quantity']:g}")
        c.drawRightString(cols[2], yy, f"{l['unit_price']:,.2f}")
        c.drawRightString(cols[3], yy, f"{l['total']:,.2f}")
        yy -= 20
    c.line(50, yy + 8, right, yy + 8)

    vat_pct = round(inv["vat_amount"] / inv["subtotal"] * 100) if inv["subtotal"] else 0
    for label, val in [("סה\"כ לפני מע\"מ", inv["subtotal"]), (f"מע\"מ {vat_pct}%", inv["vat_amount"]), ("סה\"כ לתשלום (₪)", inv["total"])]:
        yy -= 20
        c.setFont("ArialBd" if "לתשלום" in label else "Arial", 12)
        c.drawRightString(cols[2], yy, heb(label))
        c.drawRightString(cols[3], yy, f"{val:,.2f}")
    c.setFont("Arial", 9)
    c.drawRightString(right, 60, heb("מסמך דמה לצורכי בדיקה בלבד. הספק והפרטים בדויים."))
    c.save()


def pdf_to_png(pdf: Path, png: Path, photo: bool, rng: random.Random) -> None:
    page = pypdfium2.PdfDocument(str(pdf))[0]
    img = page.render(scale=2).to_pil().convert("RGB")
    if photo:
        # "צילום בטלפון": רקע, זווית קלה וטשטוש
        img = img.rotate(rng.uniform(3, 6), expand=True, fillcolor=(205, 200, 190))
        bg = Image.new("RGB", (img.width + 160, img.height + 160), (150, 140, 128))
        bg.paste(img, (80, 80))
        img = bg.filter(ImageFilter.GaussianBlur(1.4)).resize((bg.width * 2 // 3, bg.height * 2 // 3))
    img.save(png)


def main() -> None:
    pdfmetrics.registerFont(TTFont("Arial", FONT))
    pdfmetrics.registerFont(TTFont("ArialBd", FONT_BOLD))
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("inv_*"):
        old.unlink()
    rng = random.Random(2026)

    # כל ספק מופיע 3-4 פעמים, בסדר אקראי ובחודשים אקראיים (פיזור טבעי)
    supplier_order = [SUPPLIERS[i % len(SUPPLIERS)] for i in range(28)]
    rng.shuffle(supplier_order)
    rent_months = iter(MONTHS)  # שכירות: חשבונית אחת בכל חודש, כמו במציאות
    invoices = [build_invoice(rng, i, sup, next(rent_months) if sup[2] == "שכירות" else rng.choice(MONTHS))
                for i, sup in enumerate(supplier_order)]

    # מקרים בעייתיים שהוכנסו בכוונה
    bad_math = invoices[7]
    bad_math["total"] = r2(bad_math["total"] + 100)  # הסכום הכולל המודפס גבוה ב-100 ש"ח
    bad_math["_planted_issue"] = "math_mismatch"

    bad_vat = invoices[12]
    bad_vat["vat_amount"] = r2(bad_vat["subtotal"] * 0.17)
    bad_vat["total"] = r2(bad_vat["subtotal"] + bad_vat["vat_amount"])
    bad_vat["_planted_issue"] = "wrong_vat_rate"

    # סכום חריג: כפי 12 מהחציון של שאר החשבוניות של אותו ספק
    outlier = invoices[19]
    peers = [x["subtotal"] for x in invoices if x is not outlier and x["supplier_vat_id"] == outlier["supplier_vat_id"]]
    factor = math.ceil(12 * median(peers) / outlier["subtotal"])
    for l in outlier["line_items"]:
        l["quantity"] = l["quantity"] * factor
        l["total"] = r2(l["quantity"] * l["unit_price"])
    outlier["subtotal"] = r2(sum(l["total"] for l in outlier["line_items"]))
    outlier["vat_amount"] = r2(outlier["subtotal"] * VAT_RATE)
    outlier["total"] = r2(outlier["subtotal"] + outlier["vat_amount"])
    outlier["_planted_issue"] = "amount_outlier"

    # חשבוניות ישראל: חשבונית מס מעל הסף מקבלת מספר הקצאה. זרע נפרד, כדי לא לשנות את שאר המספרים.
    alloc_rng = random.Random(874)
    for inv in invoices:
        threshold = allocation_threshold(date.fromisoformat(inv["invoice_date"]))
        if threshold is not None and inv["subtotal"] > threshold:
            inv["allocation_number"] = str(alloc_rng.randint(100_000_000, 999_999_999))
    # ובכוונה: חשבונית שכירות של דצמבר בלי מספר הקצאה, אף שהיא מעל הסף
    missing = next(x for x in invoices if x["category"] == "שכירות" and x["invoice_date"].startswith("2026-12"))
    missing["allocation_number"] = None
    missing["_planted_issue"] = "missing_allocation_number"

    # שתי כפולות: אותה חשבונית בדיוק, נשלחה פעמיים (פעם PDF ופעם צילום)
    for src in (invoices[4], invoices[22]):
        dup = json.loads(json.dumps(src))
        dup["_planted_issue"] = "duplicate"
        invoices.append(dup)

    # סוג קובץ: רוב ה-PDF, שלוש תמונות נקיות, שתי תמונות "מצולמות"
    kinds = ["pdf"] * len(invoices)
    for i in (3, 15, 26):
        kinds[i] = "png"
    for i in (10, 29):  # 29 היא אחת הכפולות
        kinds[i] = "photo"

    expected = []
    for i, (inv, kind) in enumerate(zip(invoices, kinds, strict=True), start=1):
        base = OUT / f"inv_{i:02d}"
        pdf = base.with_suffix(".pdf")
        draw_pdf(inv, pdf)
        if kind != "pdf":
            png = base.with_suffix(".png")
            pdf_to_png(pdf, png, photo=(kind == "photo"), rng=rng)
            pdf.unlink()
            inv["file"] = png.name
        else:
            inv["file"] = pdf.name
        inv["_file_kind"] = kind
        expected.append(inv)

    (OUT / "expected.json").write_text(json.dumps(expected, ensure_ascii=False, indent=2), encoding="utf-8")
    issues = [(e["file"], e["_planted_issue"]) for e in expected if e["_planted_issue"]]
    print(f"נוצרו {len(expected)} חשבוניות ב-{OUT}")
    for f, issue in issues:
        print(f"  {f}: {issue}")


if __name__ == "__main__":
    main()
