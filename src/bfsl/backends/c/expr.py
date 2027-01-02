from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Self

from bfsl.analysis.functions import FUNCTIONS, Function, Phase
from bfsl.analysis.layout import ModuleLayout
from bfsl.analysis.semantics import (
    BYTES,
    ERROR,
    BitfieldType,
    Semantics,
    UnionType,
    Value,
)
from bfsl.backends.c.naming import NameFormatter
from bfsl.ir import (
    Binary,
    BinaryOp,
    BitfieldDecl,
    BitfieldMember,
    Builtin,
    BuiltinValue,
    BytesLiteral,
    BytesType,
    Call,
    ConstDecl,
    Decl,
    EnumDecl,
    EnumMember,
    Expr,
    Field,
    IntLiteral,
    MemberAccess,
    Name,
    Node,
    SelfRef,
    TypeRef,
    Unary,
    UnaryOp,
)

_BINARY_C_OPS: dict[BinaryOp, str] = {
    BinaryOp.MUL: "*",
    BinaryOp.DIV: "/",
    BinaryOp.MOD: "%",
    BinaryOp.ADD: "+",
    BinaryOp.SUB: "-",
    BinaryOp.SHL: "<<",
    BinaryOp.SHR: ">>",
    BinaryOp.BIT_AND: "&",
    BinaryOp.BIT_XOR: "^",
    BinaryOp.BIT_OR: "|",
    BinaryOp.EQ: "==",
    BinaryOp.NE: "!=",
    BinaryOp.LT: "<",
    BinaryOp.GT: ">",
    BinaryOp.LE: "<=",
    BinaryOp.GE: ">=",
    BinaryOp.AND: "&&",
    BinaryOp.OR: "||",
}

_UNARY_C_OPS: dict[UnaryOp, str] = {
    UnaryOp.NOT: "!",
    UnaryOp.NEG: "-",
    UnaryOp.BIT_NOT: "~",
}


class EmitError(ValueError):
    def __init__(self, expr: Node, message: str) -> None:
        self.expr = expr
        self.message = message
        loc = getattr(expr, "loc", None)
        prefix = f"{loc}: " if loc is not None else ""
        super().__init__(f"{prefix}{type(expr).__name__}: {message}")


@dataclass(frozen=True)
class ByteOperand:
    c_expr: str
    length: int = 0
    is_vec: bool = False

    @classmethod
    def from_constant(cls, data: bytes) -> Self:
        literal = "((const uint8_t[]){" + ", ".join(f"0x{byte:02X}" for byte in data) + "})"
        return cls(c_expr=literal if data else "NULL", length=len(data))

    @classmethod
    def from_storage(cls, c_expr: str, length: int | None) -> Self:
        return cls(c_expr=c_expr, length=length or 0, is_vec=length is None)


def bytes_equal_expr(left: ByteOperand, right: ByteOperand) -> str:
    if right.is_vec and not left.is_vec:
        left, right = right, left
    if left.is_vec:
        data, length = right.c_expr, str(right.length)
        if right.is_vec:
            data, length = f"({right.c_expr}).items", f"({right.c_expr}).count"
        return f"bfsl_bytes_equals(&({left.c_expr}), {data}, {length})"
    if left.length != right.length:
        return "0"
    if not left.length:
        return "1"
    return f"memcmp({left.c_expr}, {right.c_expr}, {left.length}) == 0"


@dataclass(frozen=True)
class ExprContext:
    module_name: str
    enclosing_decl: Decl | None = None
    field_base: str = "out"
    value_expr: str | None = None
    last_expr: str | None = None
    remaining_expr: str = "bfsl_cursor_remaining(cursor)"
    local_bindings: dict[Node, str] | None = None
    pointer_exprs: frozenset[str] = frozenset({"out"})
    layout_call_expr: LayoutCallEmitter | None = None
    runtime_call_expr: RuntimeCallEmitter | None = None
    value_type: TypeRef | None = None

    def with_value(self, value_expr: str, value_type: TypeRef | None = None) -> Self:
        return replace(self, value_expr=value_expr, value_type=value_type)

    def for_element(self) -> Self:
        return replace(self, last_expr="elem")


LayoutCallEmitter = Callable[[Call, Function, ExprContext], str]
RuntimeCallEmitter = Callable[[Call, Function, ExprContext], str]


class ExprEmitter:
    def __init__(
        self,
        semantics: Semantics,
        formatter: NameFormatter,
        layout: ModuleLayout | None = None,
    ) -> None:
        self.semantics = semantics
        self.formatter = formatter
        self.layout = layout

    def try_emit(self, expr: Expr, ctx: ExprContext) -> str | None:
        try:
            return self.emit(expr, ctx)
        except EmitError:
            return None

    def emit(self, expr: Expr, ctx: ExprContext) -> str:
        if self.semantics.types.get(expr) is ERROR:
            raise EmitError(expr, "expression has semantic ERROR type")

        if isinstance(expr, (Name, MemberAccess)) and isinstance(expr.target, (ConstDecl, EnumMember)):
            return self._named_symbol(expr.target, ctx.module_name)

        cached = self.semantics.value_of(expr)
        if cached is not None and not isinstance(cached, bytes):
            return self._value_literal(cached, expr)

        match expr:
            case IntLiteral():
                return self._int_literal(expr.value)
            case BytesLiteral():
                raise EmitError(expr, "BytesLiteral has no direct scalar C expression")
            case SelfRef():
                return ctx.field_base
            case Builtin(value=BuiltinValue.VALUE):
                if ctx.value_expr is None:
                    raise EmitError(expr, "$value is not bound in this context")
                return ctx.value_expr
            case Builtin(value=BuiltinValue.REMAINING):
                return ctx.remaining_expr
            case Builtin(value=BuiltinValue.LAST):
                if ctx.last_expr is None:
                    raise EmitError(expr, "$last is not bound in this context")
                return ctx.last_expr
            case Name():
                return self._name(expr, ctx)
            case MemberAccess():
                return self._member_access(expr, ctx)
            case Unary():
                return self._unary(expr, ctx)
            case Binary():
                return self._binary(expr, ctx)
            case Call():
                return self._call(expr, ctx)
            case _:
                raise EmitError(expr, "unsupported expression node")

    def _named_symbol(self, target: ConstDecl | EnumMember, module_name: str) -> str:
        if isinstance(target, ConstDecl):
            return self.formatter.const_macro_name(module_name.upper(), target.name)
        owner = self.semantics.owner.get(target)
        if isinstance(owner, EnumDecl):
            c_enum = self.formatter.type_name("enum", module_name, owner.name)
            return self.formatter.enum_member_name(c_enum, target.name)
        return self.formatter.enum_member_name(module_name.upper(), target.name)

    def _name(self, expr: Name, ctx: ExprContext) -> str:
        if ctx.local_bindings and expr in ctx.local_bindings:
            return ctx.local_bindings[expr]
        target = expr.target
        if isinstance(target, Field):
            if ctx.local_bindings and target in ctx.local_bindings:
                return ctx.local_bindings[target]
            return f"{ctx.field_base}->{target.name}"
        raise EmitError(expr, f"unresolved or unbound name '{expr.name}'")

    def _member_access(self, expr: MemberAccess, ctx: ExprContext) -> str:
        if ctx.local_bindings and expr in ctx.local_bindings:
            return ctx.local_bindings[expr]

        operand_type = self.semantics.types.get(expr.operand)

        if isinstance(operand_type, BitfieldType) and isinstance(expr.target, BitfieldMember):
            base_c = self.emit(expr.operand, ctx)
            sep = "->" if base_c in ctx.pointer_exprs else "."
            return self.bitfield_value(f"{base_c}{sep}raw", operand_type.decl, expr.target, expr)

        if isinstance(operand_type, BitfieldType) or isinstance(expr.target, BitfieldMember):
            member_name = expr.target.name if isinstance(expr.target, BitfieldMember) else expr.member
            raise EmitError(
                expr,
                f"bitfield member '{member_name}' must be bound in local_bindings (getter extraction)",
            )

        if isinstance(operand_type, UnionType):
            member_name = expr.target.name if isinstance(expr.target, Decl) else expr.member
            raise EmitError(
                expr,
                f"union member '{member_name}' cannot use direct C member access on raw union",
            )

        base_c = self.emit(expr.operand, ctx)
        member_name = expr.target.name if isinstance(expr.target, Decl) else expr.member
        is_ptr = isinstance(expr.operand, SelfRef) or base_c in ctx.pointer_exprs
        sep = "->" if is_ptr else "."
        return f"({base_c}{sep}{member_name})"

    def bitfield_value(
        self, raw_c: str, decl: BitfieldDecl, member: BitfieldMember, expr: Expr | None = None
    ) -> str:
        layout = self.layout.bitfields.get(decl) if self.layout is not None else None
        bits = layout.members.get(member) if layout is not None else None
        if bits is None:
            raise EmitError(expr or member, f"no layout for bitfield member '{member.name}'")
        c_type = "int32_t" if bits.width < 32 else "uint64_t"
        mask = (1 << bits.width) - 1
        return f"(({c_type})((((uint64_t)({raw_c})) >> {bits.bit_offset}u) & {mask:#x}ull))"

    def _unary(self, expr: Unary, ctx: ExprContext) -> str:
        op = _UNARY_C_OPS.get(expr.op)
        if op is None:
            raise EmitError(expr, f"unsupported unary operator {expr.op!r}")
        operand_c = self.emit(expr.operand, ctx)
        return f"({op}({operand_c}))"

    def _binary(self, expr: Binary, ctx: ExprContext) -> str:
        op = _BINARY_C_OPS.get(expr.op)
        if op is None:
            raise EmitError(expr, f"unsupported binary operator {expr.op!r}")
        if expr.op in (BinaryOp.EQ, BinaryOp.NE) and self.semantics.types.get(expr.left) == BYTES:
            equal = bytes_equal_expr(self.byte_operand(expr.left, ctx), self.byte_operand(expr.right, ctx))
            return f"({equal})" if expr.op == BinaryOp.EQ else f"(!({equal}))"
        left_c = self.emit(expr.left, ctx)
        right_c = self.emit(expr.right, ctx)
        return f"(({left_c}) {op} ({right_c}))"

    def byte_operand(self, expr: Expr, ctx: ExprContext) -> ByteOperand:
        target = expr.target if isinstance(expr, (Name, MemberAccess)) else None
        data = self.semantics.value_of(target if isinstance(target, ConstDecl) else expr)
        if isinstance(data, bytes):
            return ByteOperand.from_constant(data)

        type_ref = target.type if isinstance(target, Field) else None
        if isinstance(expr, Builtin) and expr.value == BuiltinValue.VALUE:
            type_ref = ctx.value_type
        if not isinstance(type_ref, BytesType):
            raise EmitError(expr, "cannot determine how this byte sequence is stored")

        length = self.semantics.value_of(type_ref.length)
        fixed_length = length if isinstance(length, int) else None
        return ByteOperand.from_storage(self.emit(expr, ctx), fixed_length)

    def _call(self, expr: Call, ctx: ExprContext) -> str:
        fn = FUNCTIONS.get(expr.function)
        if fn is None or len(expr.args) != fn.arity:
            raise EmitError(expr, f"unknown or invalid-arity call '{expr.function}'")

        match fn.phase:
            case Phase.COMPILE:
                raise EmitError(expr, f"compile-time call '{expr.function}' was not folded")
            case Phase.LAYOUT:
                if ctx.layout_call_expr is None:
                    raise EmitError(expr, f"no layout resolver for '{expr.function}'")
                return ctx.layout_call_expr(expr, fn, ctx)
            case Phase.RUNTIME:
                if ctx.runtime_call_expr is None:
                    raise EmitError(expr, f"no runtime resolver for '{expr.function}'")
                return ctx.runtime_call_expr(expr, fn, ctx)

    @staticmethod
    def _int_literal(value: int) -> str:
        if value < 0:
            return f"({value}LL)"
        if value > 0xFFFFFFFF:
            return f"{value}ULL"
        return str(value)

    def _value_literal(self, value: Value, expr: Expr) -> str:
        if isinstance(value, bool):
            return "1" if value else "0"
        if isinstance(value, int):
            return self._int_literal(value)
        raise EmitError(expr, f"cannot emit literal for value of type {type(value).__name__}")
