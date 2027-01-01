from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Self

from bfsl.analysis.functions import FUNCTIONS, Function, Phase
from bfsl.analysis.layout import ModuleLayout
from bfsl.analysis.semantics import ERROR, Semantics, Value
from bfsl.backends.c.naming import NameFormatter
from bfsl.ir import (
    Binary,
    BinaryOp,
    BitfieldDecl,
    BitfieldMember,
    Builtin,
    BuiltinValue,
    BytesLiteral,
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
    Unary,
    UnaryOp,
    UnionDecl,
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
    def __init__(self, expr: Expr, message: str) -> None:
        self.expr = expr
        self.message = message
        loc = getattr(expr, "loc", None)
        prefix = f"{loc}: " if loc is not None else ""
        super().__init__(f"{prefix}{type(expr).__name__}: {message}")


@dataclass(frozen=True)
class ExprContext:
    module_name: str
    enclosing_decl: Decl | None = None
    field_base: str = "out"
    value_expr: str | None = None
    last_expr: str | None = None
    remaining_expr: str = "bfsl_cursor_remaining(&cursor)"
    local_bindings: dict[Node, str] | None = None
    pointer_exprs: frozenset[str] = frozenset({"out"})
    layout_call_expr: LayoutCallEmitter | None = None
    runtime_call_expr: RuntimeCallEmitter | None = None

    def with_value(self, value_expr: str) -> Self:
        return replace(self, value_expr=value_expr)

    def with_local_bindings(self, local_bindings: dict[Node, str]) -> Self:
        return replace(self, local_bindings=local_bindings)

    def for_element(self) -> Self:
        return replace(self, last_expr="elem", pointer_exprs=self.pointer_exprs | {"elem"})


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

        if isinstance(operand_type, BitfieldDecl) or isinstance(expr.target, BitfieldMember):
            member_name = expr.target.name if isinstance(expr.target, BitfieldMember) else expr.member
            raise EmitError(
                expr,
                f"bitfield member '{member_name}' must be bound in local_bindings (getter extraction)",
            )

        if isinstance(operand_type, UnionDecl):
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
        left_c = self.emit(expr.left, ctx)
        right_c = self.emit(expr.right, ctx)
        return f"(({left_c}) {op} ({right_c}))"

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
