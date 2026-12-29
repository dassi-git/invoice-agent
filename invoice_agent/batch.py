"""חילוץ הרבה חשבוניות בבת אחת דרך Message Batches API, בחצי מחיר.

מתאים לסוף חודש: מעלים את כל החשבוניות, והתוצאות מגיעות בדרך כלל תוך דקות
(לכל היותר 24 שעות). כל תוצאה נשמרת במטמון של pipeline, ולכן ההרצה הרגילה
שאחריה כבר לא שולחת אותן שוב. חשבונית שנכשלה לא נשמרת, וההרצה הרגילה תנסה אותה.

ב-Batch אין fallbacks, ולכן חשבונית שסורבה נשארת לחילוץ הרגיל, שבו יש.
"""
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import anthropic
from anthropic import transform_schema

from .extract import EFFORT, PRICE_IN, PRICE_OUT, request_params
from .models import Invoice
from .pipeline import CACHE, cache_path, find_cached

BATCH_DISCOUNT = 0.5


@dataclass
class BatchResult:
    saved: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    cost_usd: float = 0.0


def build_requests(files: list[Path]) -> list[dict]:
    """בקשה לכל קובץ שעוד לא חולץ. custom_id הוא מפתח המטמון, כדי לשמור את התוצאה בלי לזכור שמות."""
    params = {"effort": EFFORT, "format": {"type": "json_schema", "schema": transform_schema(Invoice)}}
    requests, seen = [], set()
    for f in files:
        key = cache_path(f).stem
        if find_cached(f) or key in seen:  # כבר חולץ, או אותו קובץ פעמיים
            continue
        seen.add(key)
        requests.append({"custom_id": key, "params": {**request_params(f), "output_config": params}})
    return requests


def parse_message(message) -> Invoice:
    """מה שחזר מהמודל -> Invoice. הפלט נבדק מול הסכמה שוב, גם אם ה-API כבר אכף אותה."""
    if message.stop_reason != "end_turn":
        raise ValueError(f"stop_reason={message.stop_reason}")
    text = [b.text for b in message.content if b.type == "text"]
    if not text:
        raise ValueError("אין טקסט בתשובה")
    return Invoice.model_validate_json(text[-1])  # ה-JSON נמצא בבלוק הטקסט האחרון


def cost(message) -> float:
    u = message.usage
    return (u.input_tokens * PRICE_IN + u.output_tokens * PRICE_OUT) / 1_000_000 * BATCH_DISCOUNT


def submit(files: list[Path], client: anthropic.Anthropic | None = None) -> str | None:
    requests = build_requests(files)
    if not requests:
        return None
    client = client or anthropic.Anthropic()
    return client.messages.batches.create(requests=requests).id


def wait(batch_id: str, client: anthropic.Anthropic | None = None, every: int = 30, log=print) -> None:
    client = client or anthropic.Anthropic()
    while True:
        b = client.messages.batches.retrieve(batch_id)
        if b.processing_status == "ended":
            return
        c = b.request_counts
        log(f"ממתין... הסתיימו {c.succeeded + c.errored}, בעבודה {c.processing}")
        time.sleep(every)


def collect(batch_id: str, client: anthropic.Anthropic | None = None) -> BatchResult:
    client = client or anthropic.Anthropic()
    res = BatchResult()
    CACHE.mkdir(parents=True, exist_ok=True)
    for item in client.messages.batches.results(batch_id):
        key, r = item.custom_id, item.result
        if r.type != "succeeded":
            res.failed[key] = r.type
            continue
        res.cost_usd += cost(r.message)  # גם תשובה שנזרקת עולה כסף
        try:
            invoice = parse_message(r.message)
        except ValueError as e:
            res.failed[key] = str(e)
            continue
        (CACHE / f"{key}.json").write_text(invoice.model_dump_json(indent=2), encoding="utf-8")
        res.saved.append(key)
    return res


def save_pending(batch_id: str, path: Path) -> None:
    """שומר את מזהה ה-Batch, כדי שאפשר יהיה לאסוף את התוצאות גם אם הסקריפט נעצר."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"batch_id": batch_id}), encoding="utf-8")
