"""חילוץ נתונים מחשבונית (PDF או תמונה) למבנה Invoice בעזרת Claude."""
import base64
import sys
from dataclasses import dataclass
from pathlib import Path

import anthropic
import truststore
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from config import EFFORT, MODEL  # noqa: E402

from .models import Invoice  # noqa: E402

load_dotenv(ROOT / ".env")
truststore.inject_into_ssl()  # תעודות של Windows (כולל NetFree)

# מחיר למיליון טוקנים (דולר), לפי המחירון של Claude Opus 5.6
PRICE_IN, PRICE_OUT = 4.00, 20.00

SYSTEM = """אתה מחלץ נתונים מחשבוניות וקבלות בעברית.
העתק כל ערך בדיוק כפי שהוא מודפס במסמך.
אל תתקן חישובים ואל תשלים ערכים: אם הסכום הכולל שמודפס לא תואם לחישוב, החזר את מה שמודפס.
את בדיקת החשבון עושה קוד נפרד, ולכן תיקון שלך יסתיר טעות אמיתית.
תאריכים בפורמט YYYY-MM-DD. מספר עוסק: ספרות בלבד. סכומים: מספרים, בלי סימן מטבע ובלי פסיקים."""

MEDIA_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


@dataclass
class Extraction:
    invoice: Invoice
    input_tokens: int
    output_tokens: int

    @property
    def cost_usd(self) -> float:
        return (self.input_tokens * PRICE_IN + self.output_tokens * PRICE_OUT) / 1_000_000


def _file_block(path: Path) -> dict:
    media = MEDIA_TYPES.get(path.suffix.lower())
    if media is None:
        raise ValueError(f"סוג קובץ לא נתמך: {path.name}")
    data = base64.standard_b64encode(path.read_bytes()).decode("utf-8")
    kind = "document" if media == "application/pdf" else "image"
    return {"type": kind, "source": {"type": "base64", "media_type": media, "data": data}}


class ExtractionError(Exception):
    pass


def extract(path: Path, client: anthropic.Anthropic | None = None) -> Extraction:
    client = client or anthropic.Anthropic()
    response = client.beta.messages.parse(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": EFFORT},
        system=SYSTEM,
        messages=[{
            "role": "user",
            "content": [_file_block(path), {"type": "text", "text": "חלץ את נתוני החשבונית."}],
        }],
        output_format=Invoice,
    )
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise ExtractionError(f"{path.name}: לא התקבל פלט תקין ({response.stop_reason})")
    return Extraction(response.parsed_output, response.usage.input_tokens, response.usage.output_tokens)
