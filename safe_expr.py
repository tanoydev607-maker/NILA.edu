"""AST-whitelisted mathematical expression evaluator (never eval/exec)."""

from __future__ import annotations

import ast
import math
from typing import Callable

ALLOWED_FUNCS: dict[str, Callable[[float], float]] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "exp": math.exp,
    "log": math.log,
    "sqrt": math.sqrt,
    "abs": abs,
}

ALLOWED_CONSTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}

_MAX_AST_NODES = 120


class UnsafeExpressionError(ValueError):
    pass


def _validate_node(node: ast.AST, counter: list[int]) -> None:
    counter[0] += 1
    if counter[0] > _MAX_AST_NODES:
        raise UnsafeExpressionError("Expression is too complex.")

    if isinstance(node, ast.Expression):
        _validate_node(node.body, counter)
    elif isinstance(node, ast.Constant):
        if not isinstance(node.value, (int, float)) or isinstance(node.value, bool):
            raise UnsafeExpressionError("Only numeric constants are allowed.")
    elif isinstance(node, ast.Name):
        if node.id != "x" and node.id not in ALLOWED_CONSTS:
            raise UnsafeExpressionError(f"Identifier '{node.id}' is not allowed.")
    elif isinstance(node, ast.BinOp):
        if not isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
            raise UnsafeExpressionError("Unsupported binary operator.")
        _validate_node(node.left, counter)
        _validate_node(node.right, counter)
    elif isinstance(node, ast.UnaryOp):
        if not isinstance(node.op, (ast.UAdd, ast.USub)):
            raise UnsafeExpressionError("Only unary +/- is allowed.")
        _validate_node(node.operand, counter)
    elif isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED_FUNCS:
            raise UnsafeExpressionError("Only whitelisted math functions (sin, cos, tan, exp, log, sqrt, abs) are allowed.")
        if node.keywords or len(node.args) != 1:
            raise UnsafeExpressionError("Math functions take exactly 1 positional argument.")
        _validate_node(node.args[0], counter)
    else:
        raise UnsafeExpressionError(f"Disallowed syntax element: {type(node).__name__}")


def _eval_ast(node: ast.AST, x: float) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body, x)
    if isinstance(node, ast.Constant):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id == "x":
            return float(x)
        return ALLOWED_CONSTS[node.id]
    if isinstance(node, ast.UnaryOp):
        val = _eval_ast(node.operand, x)
        return -val if isinstance(node.op, ast.USub) else val
    if isinstance(node, ast.BinOp):
        left = _eval_ast(node.left, x)
        right = _eval_ast(node.right, x)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            # Guard huge exponents
            if abs(right) > 100:
                raise ValueError("Exponent too large")
            return left**right
    if isinstance(node, ast.Call):
        fn = ALLOWED_FUNCS[node.func.id]  # type: ignore[attr-defined]
        arg = _eval_ast(node.args[0], x)
        return float(fn(arg))
    raise UnsafeExpressionError("Invalid AST node.")


def compile_safe_expr(expr: str, x_range: tuple[float, float] = (-5.0, 5.0)) -> Callable[[float], float]:
    """Parse, validate, sample-check, and return a pure evaluator f(x) -> float."""
    if not isinstance(expr, str) or not expr.strip():
        raise UnsafeExpressionError("Expression cannot be empty.")
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as exc:
        raise UnsafeExpressionError(f"Invalid math syntax: {exc.msg}") from exc

    _validate_node(tree, [0])

    x_min, x_max = float(x_range[0]), float(x_range[1])
    if x_max <= x_min:
        raise UnsafeExpressionError("x_range max must exceed min.")

    def fn(x: float) -> float:
        return _eval_ast(tree, x)

    # Sample 200 points and require at least one finite value
    finite_count = 0
    for i in range(200):
        xv = x_min + (x_max - x_min) * (i / 199.0)
        try:
            yv = fn(xv)
            if isinstance(yv, (int, float)) and not isinstance(yv, complex) and math.isfinite(yv):
                finite_count += 1
        except Exception:
            continue

    if finite_count == 0:
        raise UnsafeExpressionError("Expression produces no finite real values on the given x_range.")
    return fn
