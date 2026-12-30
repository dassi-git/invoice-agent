"""מחלץ חשבונית אחת ומשווה לתשובה הנכונה ב-expected.json.

הרצה:  .venv/Scripts/python scripts/try_one.py inv_08.pdf
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from invoice_agent.extract import extract  # noqa: E402

FIELDS = ["supplier_name", "supplier_vat_id", "invoice_number", "invoice_date",
          "document_type", "subtotal", "vat_amount", "total", "currency", "category"]


def same(a, b) -> bool:
    if isinstance(b, float) or isinstance(a, float):
        return abs(float(a) - float(b)) < 0.005
    return str(a).strip() == str(b).strip()


def compare(got: dict, want: dict) -> list[tuple[str, object, object, bool]]:
    rows = [(f, got[f], want[f], same(got[f], want[f])) for f in FIELDS]
    # מספר הקצאה נספר רק כשיש אחד באחד הצדדים: null מול null בחשבונית קטנה לא מוסיף "הצלחה" למדד
    alloc = (got.get("allocation_number"), want.get("allocation_number"))
    if any(alloc):
        rows.append(("allocation_number", *alloc, same(*(a or "" for a in alloc))))
    rows.append(("line_items (count)", len(got["line_items"]), len(want["line_items"]),
                 len(got["line_items"]) == len(want["line_items"])))
    # אם מספר השורות שונה, משווים רק את המשותפות (ההפרש כבר נספר בשורה הקודמת)
    for i, (g, w) in enumerate(zip(got["line_items"], want["line_items"], strict=False), 1):
        for f in ("description", "quantity", "unit_price", "total"):
            rows.append((f"line {i}.{f}", g[f], w[f], same(g[f], w[f])))
    return rows


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else "inv_01.pdf"
    expected = {e["file"]: e for e in json.loads((ROOT / "samples/expected.json").read_text(encoding="utf-8"))}
    result = extract(ROOT / "samples" / name)
    rows = compare(result.invoice.model_dump(), expected[name])
    ok = sum(r[3] for r in rows)
    for field, got, want, good in rows:
        print(f"{'OK ' if good else 'XX '} {field}: {got}" + ("" if good else f"   (expected: {want})"))
    print(f"\n{ok}/{len(rows)} fields correct | tokens in {result.input_tokens}, out {result.output_tokens} | cost ${result.cost_usd:.4f}")


if __name__ == "__main__":
    main()
