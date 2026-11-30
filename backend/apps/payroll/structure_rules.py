"""
The checks a salary structure must pass before it can be submitted, as plain functions (no Django), so they are easy to test.

Rows are evaluated in order: earnings first, then deductions, each group by its sequence. A formula or condition may use:
  * the values every slip provides (BASE_CONTEXT_NAMES), and
  * the abbreviation of any component that is calculated EARLIER in that order.
Using a component that comes later (or itself) is a forward reference and is refused. Because every reference must point
backwards, a cycle cannot exist, so no separate cycle search is needed.
"""
from __future__ import annotations

from dataclasses import dataclass

from apps.payroll.formula_engine import FormulaError, compile_formula

# Values every salary slip puts in the formula context before the first component is calculated.
BASE_CONTEXT_NAMES = frozenset({
    'base', 'variable', 'payment_days', 'total_working_days',
    'grade', 'designation', 'branch', 'department', 'date_of_joining', 'years_of_service',
})


@dataclass(frozen=True)
class StructureRow:
    abbreviation: str
    label: str
    formula: str = ''
    condition: str = ''


def describe(row: StructureRow, part: str, source: str, problem: str) -> str:
    """One user-facing message naming the component and the expression (never an amount)."""
    return f'{row.label} ({row.abbreviation}): {part} "{source}" - {problem}'


def check_rows(rows: list[StructureRow], base_names: frozenset = BASE_CONTEXT_NAMES) -> list[str]:
    """Every problem with these rows, in order; an empty list means the structure can be submitted."""
    problems: list[str] = []
    position = {}
    for index, row in enumerate(rows):
        if row.abbreviation in position:
            problems.append(f'{row.label} ({row.abbreviation}): this component is in the structure twice.')
        else:
            position[row.abbreviation] = index
    for index, row in enumerate(rows):
        for part, source in (('formula', row.formula), ('condition', row.condition)):
            if not (source or '').strip():
                continue
            try:
                names = compile_formula(source).names
            except FormulaError as exc:
                problems.append(describe(row, part, source, exc.message))
                continue
            for name in sorted(names):
                if name in base_names:
                    continue
                where = position.get(name)
                if where is None:
                    problems.append(describe(row, part, source, f'"{name}" is not a component in this structure or a known value.'))
                elif where >= index:
                    problems.append(describe(row, part, source, f'"{name}" is calculated later; move it above {row.abbreviation}.'
                                             if where > index else 'it refers to itself.'))
    return problems
