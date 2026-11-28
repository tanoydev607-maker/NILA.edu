"""Tests for AST-whitelisted math expression parser."""

from __future__ import annotations

import pytest

from app.render.safe_expr import UnsafeExpressionError, compile_safe_expr


def test_accepts_valid_expressions():
    fn1 = compile_safe_expr("x**2 + 1", (-3.0, 3.0))
    assert fn1(2.0) == 5.0

    fn2 = compile_safe_expr("sin(x) / x", (-5.0, 5.0))
    assert abs(fn2(1.0) - 0.84147098) < 1e-5


@pytest.mark.parametrize(
    "expr",
    [
        "__import__('os')",
        "x.real",
        "lambda: 1",
        "open('f')",
        "[1]",
    ],
)
def test_rejects_unsafe_expressions(expr: str):
    with pytest.raises(UnsafeExpressionError):
        compile_safe_expr(expr)


def test_rejects_non_finite_domain():
    with pytest.raises(UnsafeExpressionError):
        compile_safe_expr("log(-1 - x**2)", (-2.0, 2.0))
