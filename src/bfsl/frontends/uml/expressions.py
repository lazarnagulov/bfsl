"""Parser for the BFSL expressions written in tagged values of UML models.

The UML profile keeps expressions (``$value > 0``, ``payload_length``, ``hex("BF 01")``, ...)
as strings in BFSL syntax. This module turns such a string into IR expression nodes, following
the operators, precedence and literals of ``docs/language-design.md`` (section 6, appendix A.4
and A.6).

The textual frontend parses the same syntax with its textX grammar (#3). Once that grammar can
parse a standalone expression, this parser can be replaced by it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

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
)


class ExpressionError(ValueError):
    """An expression string that is not valid BFSL syntax."""

    def __init__(self, message: str, text: str, position: int) -> None:
        super().__init__(f"{message} at column {position + 1} in {text!r}")
        self.message = message
        self.text = text
        self.position = position


@dataclass(frozen=True)
class _Token:
    kind: str  # "int", "name", "builtin", "string", "op" or "end"
    text: str
    position: int


_TOKEN = re.compile(
    r"""
    (?P<space>\s+)
  | (?P<int>0[xX][0-9A-Fa-f]+|[0-9]+)
  | (?P<builtin>\$[A-Za-z_][A-Za-z0-9_]*)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<string>"[^"]*")
  | (?P<op>==|!=|<=|>=|<<|>>|&&|\|\||[-+*/%<>&^|!~().,])
    """,
    re.VERBOSE,
)

# Binary operators by precedence level, lowest first (appendix A.4, levels 11 down to 3).
_LEVELS: list[dict[str, BinaryOp]] = [
    {"||": BinaryOp.OR},
    {"&&": BinaryOp.AND},
    {
        "==": BinaryOp.EQ,
        "!=": BinaryOp.NE,
        "<": BinaryOp.LT,
        ">": BinaryOp.GT,
        "<=": BinaryOp.LE,
        ">=": BinaryOp.GE,
    },
    {"|": BinaryOp.BIT_OR},
    {"^": BinaryOp.BIT_XOR},
    {"&": BinaryOp.BIT_AND},
    {"<<": BinaryOp.SHL, ">>": BinaryOp.SHR},
    {"+": BinaryOp.ADD, "-": BinaryOp.SUB},
    {"*": BinaryOp.MUL, "/": BinaryOp.DIV, "%": BinaryOp.MOD},
]
_COMPARISON_LEVEL = 2  # comparisons cannot be chained

_UNARY = {"!": UnaryOp.NOT, "~": UnaryOp.BIT_NOT, "-": UnaryOp.NEG}
_BUILTINS = {value.value: value for value in BuiltinValue}


def parse_expression(text: str) -> Expr:
    """Parse one BFSL expression. Raises :class:`ExpressionError` on invalid syntax."""
    return _Parser(text).parse()


def _tokenize(text: str) -> list[_Token]:
    tokens: list[_Token] = []
    position = 0
    while position < len(text):
        match = _TOKEN.match(text, position)
        if match is None:
            raise ExpressionError(f"unexpected character {text[position]!r}", text, position)
        kind = match.lastgroup
        assert kind is not None
        if kind != "space":
            tokens.append(_Token(kind, match.group(), position))
        position = match.end()
    tokens.append(_Token("end", "", len(text)))
    return tokens


class _Parser:
    def __init__(self, text: str) -> None:
        self.text = text
        self.tokens = _tokenize(text)
        self.index = 0

    @property
    def current(self) -> _Token:
        return self.tokens[self.index]

    def advance(self) -> _Token:
        token = self.current
        self.index += 1
        return token

    def error(self, message: str, token: _Token | None = None) -> ExpressionError:
        return ExpressionError(message, self.text, (token or self.current).position)

    def expect_op(self, op: str) -> None:
        if self.current.kind != "op" or self.current.text != op:
            found = self.current.text or "end of expression"
            raise self.error(f"expected {op!r}, found {found!r}")
        self.advance()

    def parse(self) -> Expr:
        if self.current.kind == "end":
            raise self.error("empty expression")
        expr = self.binary(0)
        if self.current.kind != "end":
            raise self.error(f"unexpected {self.current.text!r}")
        return expr

    def binary(self, level: int) -> Expr:
        if level == len(_LEVELS):
            return self.unary()
        operators = _LEVELS[level]
        left = self.binary(level + 1)
        while self.current.kind == "op" and self.current.text in operators:
            token = self.advance()
            right = self.binary(level + 1)
            left = Binary(op=operators[token.text], left=left, right=right)
            if level == _COMPARISON_LEVEL and self.current.kind == "op" and self.current.text in operators:
                raise self.error("comparisons cannot be chained")
        return left

    def unary(self) -> Expr:
        if self.current.kind == "op" and self.current.text in _UNARY:
            op = _UNARY[self.advance().text]
            return Unary(op=op, operand=self.unary())
        return self.postfix()

    def postfix(self) -> Expr:
        expr = self.primary()
        while self.current.kind == "op" and self.current.text in (".", "("):
            token = self.advance()
            if token.text == ".":
                if self.current.kind != "name":
                    raise self.error("expected a member name after '.'")
                expr = MemberAccess(operand=expr, member=self.advance().text)
            else:
                if not isinstance(expr, Name):
                    raise self.error("only a function name can be called", token)
                expr = Call(function=expr.name, args=self.arguments())
        return expr

    def arguments(self) -> list[Expr]:
        args: list[Expr] = []
        if self.current.kind == "op" and self.current.text == ")":
            self.advance()
            return args
        while True:
            args.append(self.binary(0))
            if self.current.kind == "op" and self.current.text == ",":
                self.advance()
                continue
            self.expect_op(")")
            return args

    def primary(self) -> Expr:
        token = self.current
        match token.kind:
            case "int":
                self.advance()
                is_hex = token.text[:2].lower() == "0x"
                return IntLiteral(value=int(token.text[2:], 16) if is_hex else int(token.text))
            case "string":
                self.advance()
                return StringLiteral(value=token.text[1:-1])
            case "builtin":
                if token.text not in _BUILTINS:
                    raise self.error(f"unknown built-in value {token.text!r}")
                self.advance()
                return Builtin(value=_BUILTINS[token.text])
            case "name":
                self.advance()
                return SelfRef() if token.text == "Self" else Name(name=token.text)
            case "op" if token.text == "(":
                self.advance()
                expr = self.binary(0)
                self.expect_op(")")
                return expr
            case "end":
                raise self.error("unexpected end of expression")
            case _:
                raise self.error(f"unexpected {token.text!r}")
