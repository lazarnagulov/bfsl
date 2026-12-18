"""Constant evaluation.

Evaluates the expressions that must be known when the specification is compiled and stores
their values in ``Semantics.values``:

- constants (in any order; a constant that depends on itself is an error), whose value must
  fit the declared type (``u8``: 0..255, ``bytes[2]``: two bytes, ...);
- enum member values, bitfield member widths, ``expect`` values, ``switch`` case values,
  padding sizes and the arguments of compile-time built-ins (``hex``, ``ascii``, ``zeros``),
  which must be compile-time constants;
- array lengths, bytes lengths and ``size`` clauses, when they happen to be constant (for
  layout analysis); they may also depend on fields.

Integer arithmetic is exact. ``/`` and ``%`` round toward zero, as in C.

Built-in functions are evaluated as described in :mod:`bfsl.analysis.functions`. Every call of
a compile-time built-in is evaluated, wherever it appears, so an invalid ``hex("...")`` is
reported even in a runtime condition. This pass also checks that an ``assert`` only uses
constants and layout functions (``size_of``, ``offset_of``); the asserts themselves are
evaluated by layout analysis, which knows sizes and offsets.
"""

from __future__ import annotations

import operator
from collections.abc import Callable

from bfsl.analysis.functions import FUNCTIONS, InvalidArgument, Param, Phase
from bfsl.analysis.semantics import ERROR, Semantics, Value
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
    IntKind,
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
    children,
    walk,
)

LayoutCallEvaluator = Callable[[Call], Value]


def int_range(kind: IntKind) -> range:
    if kind.signed:
        return range(-(1 << (kind.bits - 1)), 1 << (kind.bits - 1))
    return range(0, 1 << kind.bits)


class NotConstant(Exception):
    """The expression depends on something that is only known when parsing."""


class _Reported(Exception):
    """The expression has an error that has already been reported."""


def evaluate_constants(sema: Semantics) -> None:
    _Evaluator(sema).run()


def evaluate_layout_expr(sema: Semantics, expr: Expr, layout_call: LayoutCallEvaluator) -> Value | None:
    evaluator = _Evaluator(sema, layout_call=layout_call)
    try:
        return evaluator.value(expr)
    except (NotConstant, _Reported):
        return None


class _Evaluator:
    def __init__(self, sema: Semantics, layout_call: LayoutCallEvaluator | None = None) -> None:
        self.sema = sema
        self.layout_call = layout_call
        self.in_progress: set[Node] = set()
        self.failed: set[Node] = set()

    def run(self) -> None:
        for node in walk(self.sema.module):
            if isinstance(node, Call) and _phase(node) is Phase.COMPILE:
                self.builtin_call(node)

        for decl in self.sema.module.declarations:
            match decl:
                case ConstDecl():
                    self.optional_type(decl.type)
                    self.try_named(decl)
                case EnumDecl():
                    for member in decl.members:
                        self.try_named(member)
                case BitfieldDecl():
                    for member in decl.members:
                        self.required(member.width, f"the width of '{member.name}'")
                        if member.expect is not None:
                            self.required(member.expect, f"the expected value of '{member.name}'")
                case CompositeDecl():
                    self.composite(decl)
                case UnionDecl():
                    for alternative in decl.alternatives:
                        self.optional_type(alternative.type)

    def composite(self, decl: CompositeDecl) -> None:
        for member in decl.members:
            match member:
                case Padding():
                    self.required(member.size, "a padding size")
                case Field():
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

    def builtin_call(self, call: Call) -> None:
        """Evaluate a call of a compile-time built-in; its arguments must be constants."""
        try:
            self.value(call)
        except NotConstant:
            self.sema.error(
                call, "not-constant", f"the arguments of {call.function} must be compile-time constants"
            )
            self.failed.add(call)
        except _Reported:
            self.failed.add(call)

    def optional_type(self, node: TypeRef) -> None:
        match node:
            case BytesType():
                self.optional(node.length)
            case ArrayType():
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
        match decl.type, value:
            case IntType(kind=kind), int() if not isinstance(value, bool) and value not in int_range(kind):
                self.sema.error(
                    decl.value,
                    "out-of-range",
                    f"{value} does not fit in {kind.value} (constant '{decl.name}')",
                )
            case BytesType(length=length_expr), bytes():
                length = self.optional(length_expr)
                if isinstance(length, int) and length != len(value):
                    self.sema.error(
                        decl.value,
                        "length-mismatch",
                        f"constant '{decl.name}' is declared as bytes[{length}] "
                        f"but its value has {len(value)} bytes",
                    )

    def static(self, node: Node) -> None:
        """Report what an ``assert`` cannot use: fields (except in layout functions) and runtime
        built-ins."""
        match node:
            case Call() if _phase(node) is Phase.LAYOUT:
                return  # evaluated by layout analysis; offset_of takes a field
            case Call() if _phase(node) is Phase.RUNTIME:
                self.sema.error(
                    node,
                    "not-constant",
                    f"an `assert` can only use constants, size_of and offset_of, not {node.function}",
                )
                return
            case Name(target=Field()):
                self.sema.error(
                    node,
                    "not-constant",
                    f"an `assert` can only use constants, size_of and offset_of, not field '{node.name}'",
                )
        for child in children(node):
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
        match expr:
            case IntLiteral() | BytesLiteral():
                return expr.value
            case Name(target=ConstDecl() | EnumMember() as target):
                return self.named(target)
            case MemberAccess(target=ConstDecl() | EnumMember() as target):
                return self.named(target)
            case Unary(op=UnaryOp.NOT):
                return not self.value(expr.operand)
            case Unary(op=UnaryOp.NEG):
                return -_integer(self.value(expr.operand))
            case Unary(op=UnaryOp.BIT_NOT):
                return ~_integer(self.value(expr.operand))
            case Binary():
                return self.binary(expr)
            case Call():
                return self.call(expr)
        raise NotConstant  # fields, $value, $remaining, $last, Self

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
        function = FUNCTIONS.get(expr.function)
        if function is None or len(expr.args) != function.arity:
            raise _Reported  # reported by type checking
        if function.phase is Phase.LAYOUT and self.layout_call is not None:
            return self.layout_call(expr)
        if function.evaluate is None:
            raise NotConstant  # known after layout analysis or when parsing
        args = [self.argument(param, arg) for param, arg in zip(function.params, expr.args, strict=True)]
        try:
            return function.evaluate(*args)
        except InvalidArgument as error:
            self.sema.error(expr.args[error.index], error.code, str(error))
            raise _Reported from None

    def argument(self, param: Param, arg: Expr) -> str | Value:
        match param:
            case Param.STRING if isinstance(arg, StringLiteral):
                return arg.value
            case Param.STRING:
                raise _Reported  # not a string literal; reported by type checking
            case Param.INTEGER:
                return _integer(self.value(arg))
        raise NotConstant  # types and fields have no compile-time value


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


def _phase(call: Call) -> Phase | None:
    function = FUNCTIONS.get(call.function)
    return function.phase if function is not None else None


def _integer(value: Value) -> int:
    """An integer operand. Type checking has already reported any other value."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise _Reported
    return value
