"""Constant evaluation.

Evaluates the expressions that must be known when the specification is compiled and stores
their values in ``Semantics.values``:

- constants (in any order; a constant that depends on itself is an error), whose value must
  fit the declared type (``u8``: 0..255, ``bytes[2]``: two bytes, ...);
- enum member values, bitfield member widths, ``expect`` values, ``switch`` case values,
  padding sizes and the argument of ``zeros``, which must be compile-time constants;
- array lengths, bytes lengths and ``size`` clauses, when they happen to be constant (for
  layout analysis); they may also depend on fields.

Integer arithmetic is exact. ``/`` and ``%`` round toward zero, as in C.

It also checks the strings of ``hex(...)``/``ascii(...)`` and that ``assert`` only uses
constants, ``size_of`` and ``offset_of``. The asserts themselves are evaluated by layout
analysis, which knows sizes and offsets.
"""

from __future__ import annotations

import operator
import re
from collections.abc import Callable

from bfsl.analysis.semantics import Semantics, Value
from bfsl.analysis.types import ERROR
from bfsl.ir import (
    ArrayType,
    Binary,
    BinaryOp,
    BitfieldDecl,
    BytesLiteral,
    BytesType,
    Call,
    CompositeDecl,
    ConstDecl,
    EnumDecl,
    EnumMember,
    Expr,
    Field,
    IntLiteral,
    IntType,
    MemberAccess,
    Name,
    Node,
    Padding,
    StringLiteral,
    TypeRef,
    Unary,
    UnaryOp,
    UnionDecl,
    walk,
)

_HEX = re.compile(r"(?:[0-9A-Fa-f]{2})*")


def decode_hex(text: str) -> bytes:
    digits = re.sub(r"\s+", "", text)
    if not _HEX.fullmatch(digits):
        raise ValueError(f'hex("{text}") must contain pairs of hexadecimal digits')
    return bytes.fromhex(digits)


def decode_ascii(text: str) -> bytes:
    if not all(0x20 <= ord(char) <= 0x7E for char in text):
        raise ValueError(f'ascii("{text}") must contain only printable ASCII characters')
    return text.encode("ascii")


_DECODERS = {"hex": decode_hex, "ascii": decode_ascii}


def int_range(kind) -> range:
    if kind.signed:
        return range(-(1 << (kind.bits - 1)), 1 << (kind.bits - 1))
    return range(0, 1 << kind.bits)


class NotConstant(Exception):
    """The expression depends on something that is only known when parsing."""


class _Reported(Exception):
    """The expression has an error that has already been reported."""


def evaluate_constants(sema: Semantics) -> None:
    _Evaluator(sema).run()


class _Evaluator:
    def __init__(self, sema: Semantics) -> None:
        self.sema = sema
        self.in_progress: set[Node] = set()
        self.failed: set[Node] = set()

    def run(self) -> None:
        for node in walk(self.sema.module):
            if isinstance(node, Call) and node.function in _DECODERS and node.args:
                arg = node.args[0]
                if isinstance(arg, StringLiteral):
                    try:
                        _DECODERS[node.function](arg.value)
                    except ValueError as error:
                        self.sema.error(arg, "invalid-literal", str(error))
                        self.failed.add(node)

        for decl in self.sema.module.declarations:
            if isinstance(decl, ConstDecl):
                self.optional_type(decl.type)
                self.try_named(decl)
            elif isinstance(decl, EnumDecl):
                for member in decl.members:
                    self.try_named(member)
            elif isinstance(decl, BitfieldDecl):
                for member in decl.members:
                    self.required(member.width, f"the width of '{member.name}'")
                    if member.expect is not None:
                        self.required(member.expect, f"the expected value of '{member.name}'")
            elif isinstance(decl, CompositeDecl):
                self.composite(decl)
            elif isinstance(decl, UnionDecl):
                for alternative in decl.alternatives:
                    self.optional_type(alternative.type)

    def composite(self, decl: CompositeDecl) -> None:
        for member in decl.members:
            if isinstance(member, Padding):
                self.required(member.size, "a padding size")
            elif isinstance(member, Field):
                self.optional_type(member.type)
                if member.size is not None:
                    self.optional(member.size)
                if member.expect is not None:
                    self.required(member.expect, f"the expected value of '{member.name}'")
                if member.switch is not None:
                    for case in member.switch.cases:
                        self.required(case.value, "a `switch` case value")
        for expr in decl.assertions:
            self.static(expr)

    # --- entry points ---

    def required(self, expr: Expr, what: str) -> Value | None:
        try:
            return self.value(expr)
        except NotConstant:
            self.sema.error(expr, "not-constant", f"{what} must be a compile-time constant")
        except _Reported:
            pass
        return None

    def optional(self, expr: Expr) -> Value | None:
        try:
            return self.value(expr)
        except (NotConstant, _Reported):
            return None

    def optional_type(self, node: TypeRef) -> None:
        if isinstance(node, BytesType):
            self.optional(node.length)
        elif isinstance(node, ArrayType):
            self.optional_type(node.element)
            if node.count is not None:
                self.optional(node.count)

    def try_named(self, node: ConstDecl | EnumMember) -> None:
        try:
            self.named(node)
        except _Reported:
            pass

    def named(self, node: ConstDecl | EnumMember) -> Value:
        """The value of a constant or enum member, evaluated once."""
        if node in self.sema.values:
            return self.sema.values[node]
        if node in self.failed:
            raise _Reported
        if node in self.in_progress:
            self.sema.error(node, "constant-cycle", f"the value of '{node.name}' depends on itself")
            self.failed.add(node)
            raise _Reported
        self.in_progress.add(node)
        try:
            value = self.value(node.value)
        except NotConstant:
            self.sema.error(
                node.value, "not-constant", f"the value of '{node.name}' must be a compile-time constant"
            )
            self.failed.add(node)
            raise _Reported from None
        except _Reported:
            self.failed.add(node)
            raise
        finally:
            self.in_progress.discard(node)
        if isinstance(node, ConstDecl):
            self.check_fits(node, value)
        self.sema.values[node] = value
        return value

    def check_fits(self, decl: ConstDecl, value: Value) -> None:
        if isinstance(decl.type, IntType) and isinstance(value, int) and not isinstance(value, bool):
            if value not in int_range(decl.type.kind):
                self.sema.error(
                    decl.value,
                    "out-of-range",
                    f"{value} does not fit in {decl.type.kind.value} (constant '{decl.name}')",
                )
        elif isinstance(decl.type, BytesType) and isinstance(value, bytes):
            length = self.optional(decl.type.length)
            if isinstance(length, int) and length != len(value):
                self.sema.error(
                    decl.value,
                    "length-mismatch",
                    f"constant '{decl.name}' is declared as bytes[{length}] "
                    f"but its value has {len(value)} bytes",
                )

    def static(self, expr: Expr) -> None:
        """Report what an ``assert`` cannot use: fields (except in offset_of), len and present."""
        if isinstance(expr, Call) and expr.function == "offset_of":
            return
        if isinstance(expr, Name) and isinstance(expr.target, Field):
            self.sema.error(
                expr,
                "not-constant",
                f"an `assert` can only use constants, size_of and offset_of, not field '{expr.name}'",
            )
        elif isinstance(expr, Call) and expr.function in ("len", "present"):
            self.sema.error(
                expr,
                "not-constant",
                f"an `assert` can only use constants, size_of and offset_of, not {expr.function}",
            )
            return
        for child in _children(expr):
            self.static(child)

    # --- evaluation ---

    def value(self, expr: Expr) -> Value:
        if expr in self.sema.values:
            return self.sema.values[expr]
        if self.sema.types.get(expr) is ERROR or expr in self.failed:
            raise _Reported
        result = self.evaluate(expr)
        self.sema.values[expr] = result
        return result

    def evaluate(self, expr: Expr) -> Value:
        if isinstance(expr, (IntLiteral, BytesLiteral)):
            return expr.value
        if isinstance(expr, (Name, MemberAccess)):
            if isinstance(expr.target, (ConstDecl, EnumMember)):
                return self.named(expr.target)
            raise NotConstant
        if isinstance(expr, Unary):
            operand = self.value(expr.operand)
            match expr.op:
                case UnaryOp.NOT:
                    return not operand
                case UnaryOp.NEG:
                    return -_integer(operand)
                case UnaryOp.BIT_NOT:
                    return ~_integer(operand)
        if isinstance(expr, Binary):
            return self.binary(expr)
        if isinstance(expr, Call):
            return self.call(expr)
        raise NotConstant  # $value, $remaining, $last, Self

    def binary(self, expr: Binary) -> Value:
        left, right = self.value(expr.left), self.value(expr.right)
        op = expr.op
        match op:
            case BinaryOp.EQ:
                return left == right
            case BinaryOp.NE:
                return left != right
            case BinaryOp.AND:
                return bool(left) and bool(right)
            case BinaryOp.OR:
                return bool(left) or bool(right)
        a, b = _integer(left), _integer(right)
        if op in (BinaryOp.DIV, BinaryOp.MOD) and b == 0:
            self.sema.error(expr, "division-by-zero", "division by zero")
            raise _Reported
        if op in (BinaryOp.SHL, BinaryOp.SHR) and b < 0:
            self.sema.error(expr, "negative-shift", "the shift amount cannot be negative")
            raise _Reported
        if op is BinaryOp.DIV:
            quotient = abs(a) // abs(b)
            return quotient if (a < 0) == (b < 0) else -quotient
        if op is BinaryOp.MOD:
            quotient = abs(a) // abs(b)
            return a - b * (quotient if (a < 0) == (b < 0) else -quotient)
        return _INTEGER_OPERATIONS[op](a, b)

    def call(self, expr: Call) -> Value:
        if expr.function in _DECODERS and len(expr.args) == 1 and isinstance(expr.args[0], StringLiteral):
            return _DECODERS[expr.function](expr.args[0].value)
        if expr.function == "zeros" and len(expr.args) == 1:
            count = _integer(self.value(expr.args[0]))
            if count < 0:
                self.sema.error(expr, "negative-count", "zeros needs a count that is not negative")
                raise _Reported
            return bytes(count)
        raise NotConstant  # size_of and offset_of are evaluated by layout analysis


_INTEGER_OPERATIONS: dict[BinaryOp, Callable[[int, int], int | bool]] = {
    BinaryOp.MUL: operator.mul,
    BinaryOp.ADD: operator.add,
    BinaryOp.SUB: operator.sub,
    BinaryOp.SHL: operator.lshift,
    BinaryOp.SHR: operator.rshift,
    BinaryOp.BIT_AND: operator.and_,
    BinaryOp.BIT_XOR: operator.xor,
    BinaryOp.BIT_OR: operator.or_,
    BinaryOp.LT: operator.lt,
    BinaryOp.GT: operator.gt,
    BinaryOp.LE: operator.le,
    BinaryOp.GE: operator.ge,
}


def _integer(value: Value) -> int:
    """An integer operand. Type checking has already reported any other value."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise _Reported
    return value


def _children(expr: Expr) -> list[Expr]:
    if isinstance(expr, Unary):
        return [expr.operand]
    if isinstance(expr, Binary):
        return [expr.left, expr.right]
    if isinstance(expr, Call):
        return list(expr.args)
    if isinstance(expr, MemberAccess):
        return [expr.operand]
    return []
