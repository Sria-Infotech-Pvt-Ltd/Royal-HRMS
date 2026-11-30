"""
The payroll formula language: a small, safe expression evaluator for salary component formulas and conditions.

Framework-independent on purpose (no Django imports), so the slip engine and its tests can use it directly.

Language (a subset of Python expression syntax, checked node by node, never passed to eval/exec):
  numbers and quoted strings          1500, 0.4, "Hyderabad"
  names                               base, variable, payment_days, BASIC, HRA, grade, ...
  arithmetic                          + - * / // %   and unary + -
  comparisons                         == != < <= > >=   (chains allowed: 0 < x <= 10)
  logic                               and, or, not
  conditional                         a if condition else b
  functions (whitelist only)          min, max, round, floor, ceil, abs
Anything else (attribute access, indexing, lambdas, calls to other names, comprehensions, f-strings ...) is refused when
the formula is parsed, with a message that says what was not allowed.

All arithmetic is Decimal. Booleans are kept as Python bools so conditions read naturally; in arithmetic True counts as 1.
"""
from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, DivisionByZero, InvalidOperation

MAX_FORMULA_LENGTH = 1000
MAX_NODES = 300

_BINARY = {
    ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b, ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b,
}
_COMPARE = {
    ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b, ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b,
}
_STRUCTURAL = (ast.Expression, ast.Load, ast.operator, ast.cmpop, ast.boolop, ast.unaryop)
_ALLOWED = (ast.Constant, ast.Name, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp, ast.Call)


# How round() and per-component rounding treat a value exactly halfway: half-up (2.5 -> 3, -2.5 -> -3; the default, and
# what most payroll rules expect) or half-even ("banker's rounding": 2.5 -> 2, 3.5 -> 4). Chosen in Payroll Settings.
ROUNDING_MODES = {'half_up': ROUND_HALF_UP, 'half_even': ROUND_HALF_EVEN}
DEFAULT_ROUNDING = 'half_up'


def _rounding(name: str):
    return ROUNDING_MODES.get(name or DEFAULT_ROUNDING, ROUND_HALF_UP)


def function_table(rounding: str = DEFAULT_ROUNDING) -> dict:
    """The whitelisted functions, with round() using the given rounding method."""
    mode = _rounding(rounding)

    def _round(value, places=0):
        places = int(_number(places))
        return _number(value).quantize(Decimal(1).scaleb(-places), rounding=mode)

    return {
        'min': lambda *args: min(_number(a) for a in args),
        'max': lambda *args: max(_number(a) for a in args),
        'round': _round,
        'floor': lambda value: Decimal(math.floor(_number(value))),
        'ceil': lambda value: Decimal(math.ceil(_number(value))),
        'abs': lambda value: abs(_number(value)),
    }


FUNCTIONS = function_table()


def round_component(value: Decimal, mode: str, step, rounding: str = DEFAULT_ROUNDING) -> Decimal:
    """A component's own rounding (PayComponent.rounding_mode / rounding_step): 'none', 'round' (to the nearest step, halfway
    by the rounding method), 'ceiling' (up to the step) or 'floor' (down to the step). A step of 1 = whole rupees."""
    step = Decimal(str(step or 1))
    if mode in (None, '', 'none') or step <= 0:
        return value
    method = {'ceiling': ROUND_CEILING, 'floor': ROUND_FLOOR}.get(mode, _rounding(rounding))
    return (value / step).quantize(Decimal(1), rounding=method) * step


class FormulaError(ValueError):
    """A formula that cannot be parsed or evaluated. `message` is safe to show to a payroll admin (it names the
    component and the formula, never any salary amount)."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _number(value) -> Decimal:
    if isinstance(value, bool):
        return Decimal(int(value))
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    raise FormulaError(f'{value!r} is not a number.')


@dataclass(frozen=True)
class Compiled:
    source: str
    tree: ast.AST
    names: frozenset


def compile_formula(source: str) -> Compiled:
    """Parse and check a formula or condition. Raises FormulaError for anything outside the language."""
    text = (source or '').strip()
    if not text:
        raise FormulaError('The formula is empty.')
    if len(text) > MAX_FORMULA_LENGTH:
        raise FormulaError(f'The formula is longer than {MAX_FORMULA_LENGTH} characters.')
    try:
        tree = ast.parse(text, mode='eval')
    except SyntaxError as exc:
        raise FormulaError(f'It could not be read (check brackets and operators near position {exc.offset or 0}).') from exc
    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_NODES:
        raise FormulaError('The formula is too long or too deeply nested.')
    # The Name node of a call like round(x) is the function, not a variable the formula reads.
    function_nodes = {id(node.func) for node in nodes if isinstance(node, ast.Call)}
    names = set()
    for node in nodes:
        if isinstance(node, _STRUCTURAL):
            if isinstance(node, ast.operator) and type(node) not in _BINARY:
                raise FormulaError(f'The operator {type(node).__name__} is not allowed.')
            continue
        if not isinstance(node, _ALLOWED):
            raise FormulaError(f'{type(node).__name__} is not allowed in a formula.')
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, str, bool)):
            raise FormulaError('Only numbers, text in quotes, True and False can be written as values.')
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS or node.keywords:
                allowed = ', '.join(sorted(FUNCTIONS))
                raise FormulaError(f'Only these functions can be used: {allowed}.')
        elif isinstance(node, ast.Name) and id(node) not in function_nodes:
            names.add(node.id)
    return Compiled(text, tree.body, frozenset(names))


def _eval(node, context: dict, functions: dict):
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, (str, bool)) else Decimal(str(node.value))
    if isinstance(node, ast.Name):
        if node.id not in context:
            raise FormulaError(f'"{node.id}" is not known here.')
        value = context[node.id]
        return value if isinstance(value, (str, bool, Decimal)) or value is None else _number(value)
    if isinstance(node, ast.BinOp):
        left, right = _number(_eval(node.left, context, functions)), _number(_eval(node.right, context, functions))
        try:
            return _BINARY[type(node.op)](left, right)
        except (DivisionByZero, InvalidOperation, ZeroDivisionError) as exc:
            raise FormulaError('It divides by zero.') from exc
    if isinstance(node, ast.UnaryOp):
        operand = _eval(node.operand, context, functions)
        if isinstance(node.op, ast.Not):
            return not _truthy(operand)
        number = _number(operand)
        return -number if isinstance(node.op, ast.USub) else +number
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            return all(_truthy(_eval(value, context, functions)) for value in node.values)
        return any(_truthy(_eval(value, context, functions)) for value in node.values)
    if isinstance(node, ast.Compare):
        left = _eval(node.left, context, functions)
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval(comparator, context, functions)
            if type(op) not in _COMPARE:
                raise FormulaError(f'The comparison {type(op).__name__} is not allowed.')
            try:
                if not _COMPARE[type(op)](_comparable(left), _comparable(right)):
                    return False
            except TypeError as exc:
                raise FormulaError('It compares text with a number.') from exc
            left = right
        return True
    if isinstance(node, ast.IfExp):
        return _eval(node.body if _truthy(_eval(node.test, context, functions)) else node.orelse, context, functions)
    if isinstance(node, ast.Call):
        return functions[node.func.id](*[_eval(arg, context, functions) for arg in node.args])
    raise FormulaError(f'{type(node).__name__} is not allowed in a formula.')


def _comparable(value):
    return _number(value) if isinstance(value, (bool, int, float)) else value


def _truthy(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, Decimal):
        return value != 0
    return bool(value)


def evaluate_amount(source: str, context: dict, rounding: str = DEFAULT_ROUNDING) -> Decimal:
    """The Decimal value of a formula. Raises FormulaError."""
    return _number(_eval(compile_formula(source).tree, context, function_table(rounding)))


def evaluate_condition(source: str, context: dict, rounding: str = DEFAULT_ROUNDING) -> bool:
    """Whether a condition holds. A blank condition always holds. Raises FormulaError."""
    if not (source or '').strip():
        return True
    return _truthy(_eval(compile_formula(source).tree, context, function_table(rounding)))


def referenced_names(source: str) -> frozenset:
    """Every variable name a formula or condition reads (function names excluded). Blank -> empty."""
    if not (source or '').strip():
        return frozenset()
    return compile_formula(source).names
