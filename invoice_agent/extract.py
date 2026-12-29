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
    def __init__(self, message: str, cost_usd: float = 0.0):
        super().__init__(message)
        self.cost_usd = cost_usd  # גם ניסיון שנכשל עלה כסף, והוא נכנס לדיווח העלות


def request_params(path: Path) -> dict:
    """הבקשה למודל, משותפת לחילוץ רגיל ולחילוץ ב-Batch."""
    return {
        "model": MODEL,
        "max_tokens": 16000,
        "system": SYSTEM,
        "messages": [{
            "role": "user",
            "content": [_file_block(path), {"type": "text", "text": "חלץ את נתוני החשבונית."}],
        }],
    }


ATTEMPTS = 2  # פלט שלא תאם לסכמה נזרק ונשלח שוב פעם אחת; אחר כך החשבונית מסומנת כנכשלה


def extract(path: Path, client: anthropic.Anthropic | None = None) -> Extraction:
    client = client or anthropic.Anthropic()
    tokens_in = tokens_out = 0
    reason = ""
    for _ in range(ATTEMPTS):
        try:
            response = client.beta.messages.parse(
                **request_params(path),
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": EFFORT},
                output_format=Invoice,
            )
        except ValueError as e:  # JSON קטוע או שלא עבר את Pydantic: לא משתמשים בו
            reason = f"פלט לא תקין ({type(e).__name__})"
            continue
        tokens_in += response.usage.input_tokens   # גם ניסיון שנזרק עולה כסף, ונספר
        tokens_out += response.usage.output_tokens
        if response.stop_reason == "end_turn" and response.parsed_output is not None:
            return Extraction(response.parsed_output, tokens_in, tokens_out)
        reason = response.stop_reason
        if reason == "refusal":  # שליחה חוזרת לא תעזור: מסמנים לבדיקה ידנית
            break
    cost = (tokens_in * PRICE_IN + tokens_out * PRICE_OUT) / 1_000_000
    raise ExtractionError(f"{path.name}: לא התקבל פלט תקין ({reason})", cost)
