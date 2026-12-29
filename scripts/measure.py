"""מריץ את התהליך המלא על כל חשבוניות הדמה ומודד:
1. דיוק החילוץ: כמה שדות חולצו נכון, מול expected.json.
2. זיהוי הבעיות: האם נתפסו בדיוק המקרים שהוכנסו בכוונה.

חשבונית שכבר חולצה נשמרת ב-data/extractions ולא נשלחת שוב, ולכן הרצה חוזרת חינמית.
הרצה:  .venv/Scripts/python scripts/measure.py
"""
import json
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from invoice_agent.pipeline import SAMPLE_CACHE, cache_path, find_cached, run  # noqa: E402
from scripts.try_one import compare  # noqa: E402


def record(files: list[Path]) -> None:
    """שומר ב-samples/extractions את פלט המודל שנמדד, כדי שה-CI יבדוק אותו (tests/test_recorded.py)."""
    SAMPLE_CACHE.mkdir(exist_ok=True)
    keep = set()
    for f in files:
        src, dst = find_cached(f), SAMPLE_CACHE / cache_path(f).name
        if src and src != dst:
            shutil.copy(src, dst)
        keep.add(dst.name)
    for old in SAMPLE_CACHE.glob("*.json"):
        if old.name not in keep:  # חשבונית דמה שכבר לא קיימת
            old.unlink()


def main() -> None:
    expected = {e["file"]: e for e in json.loads((ROOT / "samples/expected.json").read_text(encoding="utf-8"))}
    files = [ROOT / "samples" / name for name in expected]
    res = run(files)
    record(files)

    total = correct = 0
    wrong: list[str] = []
    by_kind: dict[str, list[int]] = {}
    for name, inv in res.invoices.items():
        rows = compare(inv.model_dump(), expected[name])
        ok = sum(r[3] for r in rows)
        total += len(rows)
        correct += ok
        k = by_kind.setdefault(expected[name]["_file_kind"], [0, 0])
        k[0] += ok
        k[1] += len(rows)
        wrong += [f"{name} · {f}: חולץ `{g}`, נכון `{w}`" for f, g, w, good in rows if not good]

    planted = {n: e["_planted_issue"] for n, e in expected.items() if e["_planted_issue"]}
    flagged = {n: sorted({i.code for i in found}) for n, found in res.issues.items() if found}
    caught = [n for n, code in planted.items() if code in flagged.get(n, [])]
    false_alarms = [n for n in flagged if n not in planted]

    lines = [
        f"# תוצאות מדידה ({date.today():%d.%m.%Y})", "",
        f"- חשבוניות: {len(res.invoices)} מתוך {len(files)} עובדו" + (f", {len(res.errors)} נכשלו" if res.errors else ""),
        f"- **דיוק החילוץ: {correct}/{total} שדות ({correct / total:.1%})**",
    ]
    lines += [f"  - {kind}: {ok}/{n} ({ok / n:.1%})" for kind, (ok, n) in sorted(by_kind.items())]
    lines += [
        f"- **בעיות שהוכנסו בכוונה ונתפסו: {len(caught)}/{len(planted)}**",
        f"- התרעות שווא: {len(false_alarms)}" + (f" ({', '.join(false_alarms)})" if false_alarms else ""),
        f"- קריאות API בהרצה הזו: {res.api_calls}, עלות: ${res.cost_usd:.2f}", "",
        "## בעיות שזוהו", "",
    ]
    for n, found in sorted(res.issues.items()):
        lines += [f"- {n}: {i.message}" for i in found]
    if wrong:
        lines += ["", "## שדות שחולצו לא נכון", ""] + [f"- {w}" for w in wrong]
    if res.errors:
        lines += ["", "## חשבוניות שנכשלו", ""] + [f"- {n}: {e}" for n, e in res.errors.items()]

    report = "\n".join(lines) + "\n"
    out = ROOT / "reports" / "measure.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
