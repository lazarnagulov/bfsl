"""Semantic types and type checking of expressions.

Every expression gets a semantic type (:class:`SemType`), stored in ``Semantics.types``.
The operand rules follow the language design, appendix A.4:

- Arithmetic, shift and bitwise operators (also unary ``-`` and ``~``) take integers and give
  an integer.
- ``<``, ``>``, ``<=``, ``>=`` take integers; ``==`` and ``!=`` also compare byte sequences
  and values of the same enum. Comparisons give a boolean.
- ``&&``, ``||`` and ``!`` take booleans. Integers are never converted to booleans.
- Conditions (``if``, ``where``, ``validate``, ``assert``, ``while``, ``until``) are booleans;
  lengths, counts and sizes are integers; an ``expect`` value has the type of its field.

It also checks where the built-in values and functions may appear (``$value`` only in
``where``, ``$last`` only in ``until``, ``size_of``/``offset_of`` only in ``assert``, ...) and
resolves member access (``flags.ack``, ``OptionKind.END``, ``$last.kind``) and enum members
used as ``switch`` case values.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import cast

from bfsl.analysis.semantics import Semantics
from bfsl.ir import (
    ArrayType,
    Binary,
    BinaryOp,
    BitfieldDecl,
    Builtin,
    BuiltinValue,
    BytesLiteral,
    BytesType,
    Call,
    CompositeDecl,
    ConstDecl,
    Decl,
    EnumDecl,
    EnumMember,
    Expr,
    Field,
    FormatDecl,
    IntLiteral,
    IntType,
    MemberAccess,
    Name,
    NamedType,
    Padding,
    RepeatKind,
    SelfRef,
    StringLiteral,
    StructDecl,
    SwitchCase,
    TypeRef,
    Unary,
    UnaryOp,
    UnionDecl,
)

# --- Semantic types -------------------------------------------------------------------------


class SemType:
    """The type of a value in an expression."""


@dataclass(frozen=True)
class _Simple(SemType):
    label: str

    def __str__(self) -> str:
        return self.label


INT = _Simple("integer")
BOOL = _Simple("boolean")
BYTES = _Simple("bytes")
ERROR = _Simple("<error>")
"""The type of an expression that already has an error; it is compatible with everything, so
one mistake does not cause a cascade of diagnostics."""


@dataclass(frozen=True)
class DeclType(SemType):
    """A value of a declared type."""

    decl: Decl

    def __str__(self) -> str:
        kind = {EnumDecl: "enum", BitfieldDecl: "bitfield", StructDecl: "struct", UnionDecl: "union"}
        return f"{kind.get(type(self.decl), 'type')} {self.decl.name}"


@dataclass(frozen=True)
class EnumType(DeclType):
    decl: EnumDecl


@dataclass(frozen=True)
class BitfieldType(DeclType):
    decl: BitfieldDecl


@dataclass(frozen=True)
class StructType(DeclType):
    decl: StructDecl


@dataclass(frozen=True)
class UnionType(DeclType):
    decl: UnionDecl


@dataclass(frozen=True)
class TypeName(SemType):
    """A type name used in an expression, as in ``size_of(Header)`` or ``OptionKind.END``."""

    decl: Decl

    def __str__(self) -> str:
        return f"type name '{self.decl.name}'"


@dataclass(frozen=True)
class ArrayOf(SemType):
    element: SemType

    def __str__(self) -> str:
        return f"array of {self.element}"


def value_type(node: TypeRef) -> SemType:
    """The semantic type of the values of a field, constant or alternative of this type."""
    if isinstance(node, IntType):
        return INT
    if isinstance(node, BytesType):
        return BYTES
    if isinstance(node, ArrayType):
        return ArrayOf(value_type(node.element))
    if isinstance(node, NamedType):
        target = node.target
        if isinstance(target, EnumDecl):
            return EnumType(target)
        if isinstance(target, BitfieldDecl):
            return BitfieldType(target)
        if isinstance(target, StructDecl):
            return StructType(target)
        if isinstance(target, UnionDecl):
            return UnionType(target)
    return ERROR


def compatible(expected: SemType, actual: SemType) -> bool:
    return expected == actual or ERROR in (expected, actual)


# --- Type checking --------------------------------------------------------------------------

_INTEGER_OPS = {
    BinaryOp.MUL, BinaryOp.DIV, BinaryOp.MOD, BinaryOp.ADD, BinaryOp.SUB, BinaryOp.SHL,
    BinaryOp.SHR, BinaryOp.BIT_AND, BinaryOp.BIT_XOR, BinaryOp.BIT_OR,
}  # fmt: skip
_ORDERING_OPS = {BinaryOp.LT, BinaryOp.GT, BinaryOp.LE, BinaryOp.GE}
_EQUALITY_OPS = {BinaryOp.EQ, BinaryOp.NE}
_LOGICAL_OPS = {BinaryOp.AND, BinaryOp.OR}

# Built-in functions: their result type. All of them take exactly one argument.
FUNCTIONS = {
    "hex": BYTES,
    "ascii": BYTES,
    "zeros": BYTES,
    "size_of": INT,
    "offset_of": INT,
    "len": INT,
    "present": BOOL,
}


@dataclass(frozen=True)
class _Context:
    composite: CompositeDecl | None = None  # the enclosing struct or format
    value: SemType | None = None  # type of $value, inside `where`
    last: SemType | None = None  # type of $last, inside `until`
    remaining: bool = False  # $remaining allowed (`while`/`until`)
    layout: bool = False  # size_of/offset_of allowed (`assert`)


def check_types(sema: Semantics) -> None:
    _Checker(sema).run()


class _Checker:
    def __init__(self, sema: Semantics) -> None:
        self.sema = sema

    def run(self) -> None:
        for decl in self.sema.module.declarations:
            if isinstance(decl, ConstDecl):
                self.constant(decl)
            elif isinstance(decl, EnumDecl):
                for member in decl.members:
                    self.expect(member.value, INT, _Context(), f"the value of '{member.name}'")
            elif isinstance(decl, BitfieldDecl):
                for member in decl.members:
                    self.expect(member.width, INT, _Context(), f"the width of '{member.name}'")
                    if member.expect is not None:
                        self.expect(member.expect, INT, _Context(), f"the expected value of '{member.name}'")
                    if member.where is not None:
                        self.expect(member.where, BOOL, _Context(value=INT), "a `where` condition")
            elif isinstance(decl, CompositeDecl):
                self.composite(decl)
            elif isinstance(decl, UnionDecl):
                for alternative in decl.alternatives:
                    self.type_ref(alternative.type, _Context(), remaining=True)

    def constant(self, decl: ConstDecl) -> None:
        self.type_ref(decl.type, _Context())
        declared = value_type(decl.type)
        if declared in (INT, BYTES, ERROR):
            self.expect(decl.value, declared, _Context(), f"the value of constant '{decl.name}'")
        else:
            self.sema.error(
                decl.type, "const-type", f"constant '{decl.name}' must have an integer or bytes type"
            )
            self.check(decl.value, _Context())

    def composite(self, decl: CompositeDecl) -> None:
        context = _Context(composite=decl)
        for member in decl.members:
            if isinstance(member, Padding):
                self.expect(member.size, INT, context, "a padding size")
            elif isinstance(member, Field):
                self.field(member, context)
        for expr in decl.validations:
            self.expect(expr, BOOL, context, "a `validate` condition")
        for expr in decl.assertions:
            self.expect(expr, BOOL, replace(context, layout=True), "an `assert` condition")

    def field(self, node: Field, context: _Context) -> None:
        self.type_ref(node.type, context, remaining=True)
        field_type = value_type(node.type)
        if node.size is not None:
            self.expect(node.size, INT, context, "a `size`")
        if node.condition is not None:
            self.expect(node.condition, BOOL, context, "an `if` condition")
        if node.expect is not None:
            self.expect(node.expect, field_type, context, f"the expected value of '{node.name}'")
        if node.where is not None:
            self.expect(node.where, BOOL, replace(context, value=field_type), "a `where` condition")
        if node.switch is not None:
            discriminant = self.check(node.switch.discriminant, context)
            for case in node.switch.cases:
                self.case(case, discriminant, context)
        if node.repeat is not None:
            element = field_type.element if isinstance(field_type, ArrayOf) else ERROR
            last = element if node.repeat.kind is RepeatKind.UNTIL else None
            repeat_context = replace(context, remaining=True, last=last)
            self.expect(
                node.repeat.condition, BOOL, repeat_context, f"a `{node.repeat.kind.value}` condition"
            )

    def case(self, case: SwitchCase, discriminant: SemType, context: _Context) -> None:
        value = case.value
        if isinstance(value, Name):
            if isinstance(discriminant, EnumType):
                member = _find(discriminant.decl.members, value.name)
                if member is not None:
                    value.target = member
            if value.target is None:
                self.sema.error(value, "unknown-name", f"unknown name '{value.name}'")
                self.sema.types[value] = ERROR
                return
        self.expect(value, discriminant, context, "a `switch` case value")

    def type_ref(self, node: TypeRef, context: _Context, remaining: bool = False) -> None:
        if isinstance(node, BytesType):
            length = node.length
            if remaining and isinstance(length, Builtin) and length.value is BuiltinValue.REMAINING:
                self.sema.types[length] = INT
            else:
                self.expect(length, INT, context, "a bytes length")
        elif isinstance(node, ArrayType):
            self.type_ref(node.element, context)
            if node.count is not None:
                self.expect(node.count, INT, context, "an array length")

    # --- expressions ---

    def expect(self, expr: Expr, expected: SemType, context: _Context, what: str) -> None:
        actual = self.check(expr, context)
        if not compatible(expected, actual):
            self.sema.error(expr, "type-mismatch", f"{what} must be {expected}, not {actual}")

    def check(self, expr: Expr, context: _Context, allow_type_name: bool = False) -> SemType:
        result = self.infer(expr, context)
        if isinstance(result, TypeName) and not allow_type_name:
            self.sema.error(expr, "type-mismatch", f"{result} cannot be used as a value")
            result = ERROR
        self.sema.types[expr] = result
        return result

    def infer(self, expr: Expr, context: _Context) -> SemType:
        if isinstance(expr, IntLiteral):
            return INT
        if isinstance(expr, BytesLiteral):
            return BYTES
        if isinstance(expr, StringLiteral):
            return ERROR  # only valid as the argument of hex/ascii, which do not check it
        if isinstance(expr, Builtin):
            return self.builtin(expr, context)
        if isinstance(expr, SelfRef):
            self.sema.error(expr, "misplaced", "`Self` can only be used as the argument of size_of")
            return ERROR
        if isinstance(expr, Name):
            return self.name(expr)
        if isinstance(expr, MemberAccess):
            return self.member(expr, context)
        if isinstance(expr, Unary):
            if expr.op is UnaryOp.NOT:
                self.expect(expr.operand, BOOL, context, "the operand of '!'")
                return BOOL
            self.expect(expr.operand, INT, context, f"the operand of '{expr.op.value}'")
            return INT
        if isinstance(expr, Binary):
            return self.binary(expr, context)
        if isinstance(expr, Call):
            return self.call(expr, context)
        return ERROR

    def builtin(self, expr: Builtin, context: _Context) -> SemType:
        if expr.value is BuiltinValue.VALUE:
            if context.value is None:
                self.sema.error(expr, "misplaced", "`$value` can only be used in a `where` condition")
            return context.value or ERROR
        if expr.value is BuiltinValue.LAST:
            if context.last is None:
                self.sema.error(expr, "misplaced", "`$last` can only be used in an `until` condition")
            return context.last or ERROR
        if not context.remaining:
            self.sema.error(
                expr,
                "misplaced",
                "`$remaining` can only be the whole length of a bytes field (bytes[$remaining]) "
                "or be used in a `while`/`until` condition",
            )
        return INT

    def name(self, expr: Name) -> SemType:
        target = expr.target
        if isinstance(target, ConstDecl):
            declared = value_type(target.type)
            return declared if declared in (INT, BYTES) else ERROR
        if isinstance(target, Field):
            return value_type(target.type)
        if isinstance(target, EnumMember):
            return EnumType(cast(EnumDecl, self.sema.owner[target]))
        if isinstance(target, (EnumDecl, BitfieldDecl, StructDecl, FormatDecl, UnionDecl)):
            return TypeName(target)
        return ERROR  # unresolved; already reported

    def member(self, expr: MemberAccess, context: _Context) -> SemType:
        operand = self.check(expr.operand, context, allow_type_name=True)
        if operand is ERROR:
            return ERROR
        if isinstance(operand, TypeName) and isinstance(operand.decl, EnumDecl):
            members, result = operand.decl.members, EnumType(operand.decl)
        elif isinstance(operand, BitfieldType):
            members, result = operand.decl.members, INT
        elif isinstance(operand, StructType):
            members, result = [m for m in operand.decl.members if isinstance(m, Field)], None
        else:
            self.sema.error(expr, "unknown-member", f"{operand} has no members")
            return ERROR
        target = _find(members, expr.member)
        if target is None:
            self.sema.error(expr, "unknown-member", f"{operand} has no member '{expr.member}'")
            return ERROR
        expr.target = target
        return result if result is not None else value_type(target.type)

    def binary(self, expr: Binary, context: _Context) -> SemType:
        left = self.check(expr.left, context)
        right = self.check(expr.right, context)
        op = expr.op
        has_error = ERROR in (left, right)
        if op in _INTEGER_OPS or op in _ORDERING_OPS:
            if not has_error and (left != INT or right != INT):
                self.sema.error(
                    expr, "type-mismatch", f"'{op.value}' needs integer operands, not {left} and {right}"
                )
            return INT if op in _INTEGER_OPS else BOOL
        if op in _EQUALITY_OPS:
            comparable = left == right and (left in (INT, BYTES) or isinstance(left, EnumType))
            if not has_error and not comparable:
                self.sema.error(
                    expr, "type-mismatch", f"cannot compare {left} with {right} using '{op.value}'"
                )
            return BOOL
        if not has_error and (left != BOOL or right != BOOL):
            self.sema.error(
                expr, "type-mismatch", f"'{op.value}' needs boolean operands, not {left} and {right}"
            )
        return BOOL

    def call(self, expr: Call, context: _Context) -> SemType:
        name = expr.function
        if name not in FUNCTIONS:
            self.sema.error(expr, "unknown-function", f"unknown function '{name}'")
            return ERROR
        result = FUNCTIONS[name]
        if len(expr.args) != 1:
            self.sema.error(expr, "arity", f"{name} takes 1 argument, not {len(expr.args)}")
            return result
        [arg] = expr.args

        if name in ("hex", "ascii"):
            if not isinstance(arg, StringLiteral):
                self.sema.error(arg, "type-mismatch", f'{name} takes a string literal, as in {name}("...")')
        elif name == "zeros":
            self.expect(arg, INT, context, "the argument of zeros")
        elif name in ("size_of", "offset_of") and not context.layout:
            self.sema.error(expr, "misplaced", f"{name} can only be used in an `assert`")
        elif name == "size_of":
            if isinstance(arg, SelfRef):
                if context.composite is not None:  # always: an `assert` belongs to a struct or format
                    self.sema.types[arg] = TypeName(context.composite)
            else:
                arg_type = self.check(arg, context, allow_type_name=True)
                if not isinstance(arg_type, TypeName) and arg_type is not ERROR:
                    self.sema.error(arg, "type-mismatch", "size_of takes a type name or Self")
        elif name in ("offset_of", "present"):
            self.own_field(arg, context, name)
        elif name == "len":
            arg_type = self.check(arg, context)
            if not isinstance(arg, Name) or not isinstance(arg.target, Field):
                self.sema.error(arg, "not-a-field", "len takes an array or bytes field")
            elif not isinstance(arg_type, ArrayOf) and arg_type not in (BYTES, ERROR):
                self.sema.error(arg, "type-mismatch", f"len takes an array or bytes field, not {arg_type}")
        return result

    def own_field(self, arg: Expr, context: _Context, function: str) -> None:
        """Check that ``arg`` names a field of the enclosing struct or format."""
        target = arg.target if isinstance(arg, Name) else None
        if isinstance(arg, Name) and target is None:
            return  # unresolved; already reported
        if (
            not isinstance(target, Field)
            or context.composite is None
            or self.sema.owner.get(target) is not context.composite
        ):
            self.sema.error(arg, "not-a-field", f"{function} takes a field of the enclosing struct or format")
            return
        self.sema.types[arg] = value_type(target.type)


def _find(items: list, name: str):
    return next((item for item in items if item.name == name), None)
