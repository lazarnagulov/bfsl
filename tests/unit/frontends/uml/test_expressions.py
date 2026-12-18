import re

import pytest

from bfsl.frontends.uml.expressions import ExpressionError, parse_expression
from bfsl.ir import (
    Binary,
    BinaryOp,
    Builtin,
    BuiltinValue,
    Call,
    Expr,
    IntLiteral,
    MemberAccess,
    Name,
    SelfRef,
    StringLiteral,
    Unary,
    UnaryOp,
    equivalent,
)


def binary(op: BinaryOp, left: Expr, right: Expr) -> Binary:
    return Binary(op=op, left=left, right=right)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("42", IntLiteral(value=42)),
        ("0xBF01", IntLiteral(value=0xBF01)),
        ("payload_length", Name(name="payload_length")),
        ("$remaining", Builtin(value=BuiltinValue.REMAINING)),
        ('hex("BF 01")', Call(function="hex", args=[StringLiteral(value="BF 01")])),
        ("size_of(Self)", Call(function="size_of", args=[SelfRef()])),
        ("OptionKind.END", MemberAccess(operand=Name(name="OptionKind"), member="END")),
        ("$last.kind", MemberAccess(operand=Builtin(value=BuiltinValue.LAST), member="kind")),
        ("-x", Unary(op=UnaryOp.NEG, operand=Name(name="x"))),
        ("!present(f)", Unary(op=UnaryOp.NOT, operand=Call(function="present", args=[Name(name="f")]))),
        (
            "a + b * c",
            binary(BinaryOp.ADD, Name(name="a"), binary(BinaryOp.MUL, Name(name="b"), Name(name="c"))),
        ),
        (
            "a - b - c",
            binary(BinaryOp.SUB, binary(BinaryOp.SUB, Name(name="a"), Name(name="b")), Name(name="c")),
        ),
        (
            "(a + b) * c",
            binary(BinaryOp.MUL, binary(BinaryOp.ADD, Name(name="a"), Name(name="b")), Name(name="c")),
        ),
        (
            "flags & 1 != 0",
            binary(
                BinaryOp.NE,
                binary(BinaryOp.BIT_AND, Name(name="flags"), IntLiteral(value=1)),
                IntLiteral(value=0),
            ),
        ),
        (
            "a < 1 || b && c",
            binary(
                BinaryOp.OR,
                binary(BinaryOp.LT, Name(name="a"), IntLiteral(value=1)),
                binary(BinaryOp.AND, Name(name="b"), Name(name="c")),
            ),
        ),
        ("f(a, 1)", Call(function="f", args=[Name(name="a"), IntLiteral(value=1)])),
    ],
)
def test_parses(text: str, expected: Expr) -> None:
    assert equivalent(parse_expression(text), expected)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "empty expression"),
        ("1 +", "unexpected end"),
        ("a < b < c", "cannot be chained"),
        ("$foo", "unknown built-in"),
        ("a(", "unexpected end"),
        ("(a", "expected ')'"),
        ("a b", "unexpected 'b'"),
        ("a @ b", "unexpected character"),
        ("1(2)", "only a function name"),
        ("a.", "member name"),
    ],
)
def test_rejects(text: str, message: str) -> None:
    with pytest.raises(ExpressionError, match=re.escape(message)):
        parse_expression(text)
