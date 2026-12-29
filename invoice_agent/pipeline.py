"""התהליך המלא: חילוץ (עם שמירה במטמון), בדיקת חשבון, חריגות ושמירה במסד."""
import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from . import db
from .anomalies import find_duplicates, find_outliers
from .extract import ExtractionError, extract
from .models import Invoice
from .validate import Issue, check_fields, check_math

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "extractions"
# התשובות האמיתיות של המודל על חשבוניות הדמה, שמורות בגיט: כך אפשר להריץ את כל
# התהליך בלי מפתח ובלי עלות, וה-CI בודק את הכללים מול פלט אמיתי ולא רק מול התשובות הנכונות.
SAMPLE_CACHE = ROOT / "samples" / "extractions"
DB_PATH = ROOT / "data" / "invoices.db"


@dataclass
class RunResult:
    invoices: dict[str, Invoice] = field(default_factory=dict)
    issues: dict[str, list[Issue]] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    cost_usd: float = 0.0
    api_calls: int = 0


def cache_path(path: Path) -> Path:
    """המטמון לפי תוכן הקובץ ולא לפי שמו: קובץ שהוחלף באותו שם ייקרא מחדש."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:20]
    return CACHE / f"{digest}.json"


def find_cached(path: Path) -> Path | None:
    name = cache_path(path).name
    return next((d / name for d in (CACHE, SAMPLE_CACHE) if (d / name).exists()), None)


def _extract_cached(path: Path) -> tuple[Invoice, float, bool]:
    """מחזיר (חשבונית, עלות, האם נקרא ה-API). חשבונית שכבר חולצה לא נשלחת שוב."""
    cached = find_cached(path)
    if cached:
        return Invoice.model_validate_json(cached.read_text(encoding="utf-8")), 0.0, False
    result = extract(path)
    CACHE.mkdir(parents=True, exist_ok=True)
    cache_path(path).write_text(result.invoice.model_dump_json(indent=2), encoding="utf-8")
    return result.invoice, result.cost_usd, True


def estimate(files: list[Path]) -> tuple[int, float]:
    """לפני הרצה: כמה חשבוניות באמת יישלחו ל-API, וכמה זה צפוי לעלות."""
    import sys
    sys.path.insert(0, str(ROOT))
    from config import AVG_COST_PER_INVOICE
    new = [f for f in files if not find_cached(f)]
    return len(new), round(len(new) * AVG_COST_PER_INVOICE, 2)


def analyze(invoices: dict[str, Invoice]) -> dict[str, list[Issue]]:
    issues = {name: check_fields(inv) + check_math(inv) for name, inv in invoices.items()}
    for found in (find_duplicates(invoices), find_outliers(invoices)):
        for name, extra in found.items():
            issues[name].extend(extra)
    return issues


def run(files: list[Path], workers: int = 4, db_path: Path = DB_PATH) -> RunResult:
    res = RunResult()
    files = sorted(files)
    with ThreadPoolExecutor(workers) as pool:
        futures = {f.name: pool.submit(_extract_cached, f) for f in files}
    for name, fut in futures.items():
        try:
            inv, cost, called = fut.result()
        except Exception as e:  # חשבונית שנכשלה מסומנת, ולא עוצרת את השאר
            res.errors[name] = str(e)
            if isinstance(e, ExtractionError):
                res.cost_usd += e.cost_usd
            continue
        res.invoices[name] = inv
        res.cost_usd += cost
        res.api_calls += called
    res.issues = analyze(res.invoices)
    con = db.connect(db_path)
    for name, inv in res.invoices.items():
        db.save(con, name, inv, res.issues[name])
    con.close()
    return res
