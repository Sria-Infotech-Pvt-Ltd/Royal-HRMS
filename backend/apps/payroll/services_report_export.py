"""CSV and Excel export of a report dict (see services_slip_reports). Cells that start with = + - @ are prefixed so a spreadsheet never runs them as a formula."""
from __future__ import annotations

import csv
import io

from openpyxl import Workbook

CSV_TYPE = 'text/csv'
XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _safe(value):
    text = '' if value is None else str(value)
    return "'" + text if text[:1] in ('=', '+', '@') or (text[:1] == '-' and not _is_number(text)) else text


def _is_number(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False


def _table(report: dict) -> list:
    keys = [column['key'] for column in report['columns']]
    table = [[column['label'] for column in report['columns']]]
    table += [[_safe(row.get(key, '')) for key in keys] for row in report['rows']]
    totals = report.get('totals') or {}
    if totals:
        table.append([_safe('Totals')] + [_safe(totals.get(key, '')) for key in keys[1:]])
    return table


def to_csv(report: dict) -> bytes:
    out = io.StringIO()
    csv.writer(out, lineterminator='\r\n').writerows(_table(report))
    return out.getvalue().encode('utf-8-sig')


def to_xlsx(report: dict) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = report['title'][:30]
    for row in _table(report):
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
