"""Calculator plugin: safe arithmetic evaluation via AST walking (no eval)."""

from __future__ import annotations

import ast
import math
import operator
from collections.abc import Callable, Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices


class CalculatorError(Exception):
    """The expression is invalid or unsupported."""


_MAX_EXPONENT = 1000.0
_MAX_MAGNITUDE = 1e100


def _safe_pow(base: float, exponent: float) -> float:
    if abs(exponent) > _MAX_EXPONENT:
        raise CalculatorError(f"exponent too large (max {_MAX_EXPONENT:g})")
    return float(operator.pow(base, exponent))


_BINARY_OPERATORS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: _safe_pow,
}

_UNARY_OPERATORS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_FUNCTIONS: dict[str, Callable[..., float]] = {
    "sqrt": math.sqrt,
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
    "log": math.log,
    "min": min,
    "max": max,
}

_CONSTANTS: dict[str, float] = {"pi": math.pi, "e": math.e, "tau": math.tau}


class CalculatorPlugin:
    """Evaluates arithmetic expressions with a whitelisted AST walker."""

    metadata = PluginMetadata(
        name="calculator",
        description=(
            "Evaluate an arithmetic expression exactly. Call this for ANY "
            "calculation instead of doing math yourself. Supports + - * / "
            "// % ** and parentheses; functions sqrt, abs, round, floor, "
            "ceil, log, min, max; constants pi, e, tau."
        ),
        permissions=(),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "expression": {
                "type": "string",
                "description": "The expression to evaluate, e.g. '(2 + 3) * sqrt(16)'.",
            }
        },
        "required": ["expression"],
        "additionalProperties": False,
    }

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        expression = str(arguments.get("expression", "")).strip()
        if not expression:
            return "ERROR: 'expression' is required"
        try:
            value = _evaluate(expression)
        except CalculatorError as exc:
            return f"ERROR: {exc}"
        if abs(value) > _MAX_MAGNITUDE:
            return "ERROR: result magnitude too large"
        if float(value).is_integer() and abs(value) < 1e15:
            return f"{expression} = {int(value)}"
        return f"{expression} = {value:g}"


def _evaluate(expression: str) -> float:
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise CalculatorError(f"not a valid expression: {exc.msg}") from exc
    return _evaluate_node(tree.body)


def _evaluate_node(node: ast.expr) -> float:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, int | float):
            raise CalculatorError(f"unsupported literal: {node.value!r}")
        return float(node.value)
    if isinstance(node, ast.BinOp):
        apply = _BINARY_OPERATORS.get(type(node.op))
        if apply is None:
            raise CalculatorError(f"unsupported operator: {type(node.op).__name__}")
        left, right = _evaluate_node(node.left), _evaluate_node(node.right)
        try:
            return float(apply(left, right))
        except ZeroDivisionError as exc:
            raise CalculatorError("division by zero") from exc
        except (OverflowError, ValueError) as exc:
            raise CalculatorError(str(exc) or "arithmetic overflow") from exc
    if isinstance(node, ast.UnaryOp):
        apply_unary = _UNARY_OPERATORS.get(type(node.op))
        if apply_unary is None:
            raise CalculatorError(f"unsupported operator: {type(node.op).__name__}")
        return float(apply_unary(_evaluate_node(node.operand)))
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCTIONS:
            raise CalculatorError("only these functions are allowed: " + ", ".join(_FUNCTIONS))
        if node.keywords:
            raise CalculatorError("keyword arguments are not supported")
        # Integral values pass as int: round(x, 2.0) and similar would fail.
        args = [
            int(value) if value.is_integer() else value
            for value in (_evaluate_node(argument) for argument in node.args)
        ]
        try:
            return float(_FUNCTIONS[node.func.id](*args))
        except (TypeError, ValueError, OverflowError) as exc:
            raise CalculatorError(f"{node.func.id}: {exc}") from exc
    if isinstance(node, ast.Name):
        if node.id in _CONSTANTS:
            return _CONSTANTS[node.id]
        raise CalculatorError(f"unknown name '{node.id}'")
    raise CalculatorError(f"unsupported syntax: {type(node).__name__}")


def create_plugin(services: PluginServices) -> Plugin:
    return CalculatorPlugin()
