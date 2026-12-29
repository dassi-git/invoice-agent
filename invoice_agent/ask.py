"""שאלה בעברית -> תוכנית שאילתה (המודל) -> חישוב (הקוד).

המודל מחזיר רק QueryPlan: איזו פונקציה מהרשימה הסגורה, אילו פרמטרים,
ומשפט שמסביר איך הבין את השאלה. את המספרים מחשב SQL ב-queries.py.
"""
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Literal

import anthropic
from pydantic import BaseModel, Field

from .extract import MODEL, PRICE_IN, PRICE_OUT  # noqa: F401  (truststore נטען שם)
from .models import CATEGORIES, Category
from .queries import QUERIES, Table, run_query

QueryName = Literal["total_by_category", "total_by_supplier", "monthly_totals",
                    "list_invoices", "list_issues", "vat_total", "unsupported"]


class QueryPlan(BaseModel):
    query: QueryName = Field(description="הפונקציה המתאימה, או unsupported אם אין כזו")
    start_date: str | None = Field(description="תחילת הטווח YYYY-MM-DD, או null לכל התקופה")
    end_date: str | None = Field(description="סוף הטווח YYYY-MM-DD, כולל")
    category: Category | None
    supplier: str | None = Field(description="שם ספק בדיוק כפי שמופיע ברשימת הספקים, או null")
    status: Literal["ok", "needs_review", "approved"] | None
    n: int | None = Field(description="כמה תוצאות להחזיר, רק בשאלות כמו 'שלושת הספקים היקרים'")
    understood_as: str = Field(description="משפט קצר בעברית: איך הבנת את השאלה")


@dataclass
class Answer:
    plan: QueryPlan
    table: Table | None
    cost_usd: float


def _system(suppliers: list[str], today: date) -> str:
    funcs = "\n".join(f"- {name}: {desc}" for name, (_, desc) in QUERIES.items())
    return f"""אתה מתרגם שאלות בעברית על הוצאות הארגון לתוכנית שאילתה.
אל תחשב ואל תנחש מספרים. רק בחר פונקציה אחת מהרשימה ומלא פרמטרים; קוד יחשב את התשובה.
אם אף פונקציה לא עונה על השאלה, בחר unsupported והסבר ב-understood_as מה אפשר לשאול.

היום: {today:%Y-%m-%d}. "החודש" = החודש הנוכחי, "ברבעון" = שלושת החודשים האחרונים כולל הנוכחי.
פונקציות:
{funcs}
קטגוריות: {", ".join(CATEGORIES)}
ספקים: {", ".join(suppliers)}"""


def ask(question: str, con: sqlite3.Connection, client: anthropic.Anthropic | None = None,
        today: date | None = None) -> Answer:
    client = client or anthropic.Anthropic()
    suppliers = [r[0] for r in con.execute("SELECT DISTINCT supplier_name FROM invoices ORDER BY 1")]
    response = client.beta.messages.parse(
        model=MODEL,
        max_tokens=4000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "low"},
        system=_system(suppliers, today or date.today()),
        messages=[{"role": "user", "content": question}],
        output_format=QueryPlan,
    )
    cost = (response.usage.input_tokens * PRICE_IN + response.usage.output_tokens * PRICE_OUT) / 1_000_000
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise RuntimeError(f"לא התקבלה תוכנית תקינה ({response.stop_reason})")
    plan = response.parsed_output
    if plan.query == "unsupported":
        return Answer(plan, None, cost)
    table = run_query(con, plan.query, start=plan.start_date, end=plan.end_date, category=plan.category,
                      supplier=plan.supplier, status=plan.status, n=plan.n)
    return Answer(plan, table, cost)


def format_table(t: Table) -> str:
    def cell(v):
        return f"{v:,.2f}" if isinstance(v, float) else str(v)
    lines = [t.title, " | ".join(t.columns)]
    lines += [" | ".join(cell(v) for v in row) for row in t.rows] or ["(אין תוצאות)"]
    if t.total is not None:
        lines.append(t.total_text())
    return "\n".join(lines)
