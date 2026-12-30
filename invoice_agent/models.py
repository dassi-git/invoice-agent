"""מבנה הנתונים של חשבונית, כפי שהמודל צריך להחזיר אותו."""
from typing import Literal

from pydantic import BaseModel, Field

DocumentType = Literal["חשבונית מס", "חשבונית מס/קבלה", "קבלה", "אחר"]
Category = Literal["משרד", "תוכנה", "שכירות", "ספקים", "נסיעות", "אחר"]
CATEGORIES = list(Category.__args__)


class LineItem(BaseModel):
    description: str = Field(description="תיאור הפריט כפי שמודפס")
    quantity: float
    unit_price: float = Field(description="מחיר ליחידה לפני מע\"מ")
    total: float = Field(description="סך השורה לפני מע\"מ, כפי שמודפס")


class Invoice(BaseModel):
    supplier_name: str
    supplier_vat_id: str = Field(description="מספר עוסק מורשה / ח.פ, ספרות בלבד")
    invoice_number: str
    invoice_date: str = Field(description="תאריך בפורמט YYYY-MM-DD")
    document_type: DocumentType
    line_items: list[LineItem]
    subtotal: float = Field(description="סה\"כ לפני מע\"מ, כפי שמודפס")
    vat_amount: float = Field(description="סכום המע\"מ, כפי שמודפס")
    total: float = Field(description="סה\"כ לתשלום, כפי שמודפס")
    currency: str = Field(description="קוד מטבע, למשל ILS")
    allocation_number: str | None = Field(
        default=None, description="מספר הקצאה של רשות המסים (חשבוניות ישראל), ספרות בלבד, אם מודפס; אחרת null")
    category: Category = Field(description="סוג ההוצאה: משרד (ציוד, דפוס), תוכנה (מנויים, תקשורת), שכירות, ספקים (שירותים ומזון), נסיעות, אחר")
