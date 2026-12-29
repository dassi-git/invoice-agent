"""דוח Excel חודשי מתוך המסד: סיכום לפי קטגוריה, לפי ספק, כל החשבוניות וחריגות."""
import sqlite3
from calendar import monthrange
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .queries import Table, list_invoices, list_issues, total_by_category, total_by_supplier

HEADER = PatternFill("solid", fgColor="1F4E78")
WARN = PatternFill("solid", fgColor="FCE4D6")


def _sheet(wb: Workbook, title: str, table: Table, first: bool = False) -> None:
    ws = wb.active if first else wb.create_sheet()
    ws.title = title
    ws.sheet_view.rightToLeft = True
    ws.append(table.columns)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEADER
        c.alignment = Alignment(horizontal="center")
    for row in table.rows:
        ws.append(list(row))
    if table.total is not None:
        # שורת סה"כ בשקלים, ושורה נפרדת לכל מטבע זר (לא מחברים מטבעות)
        totals = [("סה\"כ (₪)", table.total)] + [(f"סה\"כ ({c}, בלי המרה)", v) for c, v in sorted(table.foreign.items())]
        for label, value in totals:
            row = [label] + [None] * (len(table.columns) - 1)
            row[table.total_col] = value
            ws.append(row)
            for c in ws[ws.max_row]:
                c.font = Font(bold=True)
    for row in ws.iter_rows(min_row=2):
        for c in row:
            if isinstance(c.value, float):
                c.number_format = "#,##0.00"
            if c.value == "needs_review":
                c.fill = WARN
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 10), 70)


def monthly_report(con: sqlite3.Connection, month: str, out_dir: Path) -> Path:
    """month בפורמט YYYY-MM."""
    y, m = map(int, month.split("-"))
    start, end = f"{month}-01", f"{month}-{monthrange(y, m)[1]:02d}"
    wb = Workbook()
    _sheet(wb, "לפי קטגוריה", total_by_category(con, start, end), first=True)
    _sheet(wb, "לפי ספק", total_by_supplier(con, start, end))
    _sheet(wb, "כל החשבוניות", list_invoices(con, start, end))
    issues = list_issues(con, start, end)
    _sheet(wb, f"לבדיקה ({len(issues.rows)})", issues)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"report_{month}.xlsx"
    wb.save(path)
    return path
