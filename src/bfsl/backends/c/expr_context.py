from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from bfsl.analysis.functions import Function, Phase
from bfsl.analysis.semantics import Value
from bfsl.backends import AnalysisContext
from bfsl.backends.c.expr import EmitError, ExprContext, ExprEmitter
from bfsl.backends.c.naming import NameFormatter
from bfsl.ir.nodes import (
    BitfieldDecl,
    Builtin,
    BuiltinValue,
    Call,
    ConstDecl,
    Decl,
    EnumMember,
    Expr,
    Field,
    FormatDecl,
    IntLiteral,
    MemberAccess,
    Name,
    NamedType,
    SelfRef,
)

LayoutResolver = Callable[[Call, Function, ExprContext], str]


@dataclass(frozen=True)
class BitfieldBinding:
    key: str
    field_name: str
    member_name: str
    bf_c_type: str
    getter_fn_name: str
    local_var: str
    c_type: str = "uint64_t"


def decl_kind_tag(target: Decl) -> str | None:
    from bfsl.ir.nodes import EnumDecl, StructDecl, UnionDecl

    mapping: dict[type[Decl], str] = {
        EnumDecl: "enum",
        BitfieldDecl: "bitfield",
        UnionDecl: "union",
        StructDecl: "struct",
        FormatDecl: "format",
        ConstDecl: "const",
    }
    return mapping.get(type(target))


def try_int_literal(expr: Any) -> str | None:
    if isinstance(expr, IntLiteral):
        return str(expr.value)
    return None


def const_int(expr: Expr | None, analysis: AnalysisContext | None) -> int | None:
    if expr is None:
        return None
    if analysis is not None:
        val: Value | None = analysis.semantics.value_of(expr)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    if isinstance(expr, IntLiteral):
        return expr.value
    return None


def const_int_expr(
    node: ConstDecl | EnumMember,
    fallback_expr: Expr | None,
    analysis: AnalysisContext | None,
) -> str | None:
    if analysis is not None:
        val = analysis.semantics.value_of(node)
        if isinstance(val, int) and not isinstance(val, bool):
            return str(val)
    return try_int_literal(fallback_expr)


def emit_expr(emitter: ExprEmitter | None, expr: Expr | None, ctx: ExprContext) -> str:
    if expr is None:
        raise ValueError("Expected non-None IR expression")
    if emitter is None:
        raise ValueError(f"ExprEmitter is required to emit {type(expr).__name__}")
    return emitter.emit(expr, ctx)


def emit_length_expr(
    expr: Expr | None,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    ctx: ExprContext,
) -> str:
    const_val = const_int(expr, analysis)
    if const_val is not None and const_val >= 0:
        return str(const_val)
    if isinstance(expr, Builtin) and expr.value == BuiltinValue.REMAINING:
        return ctx.remaining_expr
    return emit_expr(emitter, expr, ctx)


def make_layout_resolvers(
    decl: FormatDecl,
    struct_c_type: str,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
) -> dict[Phase, LayoutResolver]:
    def _resolve_size_of(call: Call, ctx: ExprContext) -> str:
        if analysis is None or len(call.args) != 1:
            raise EmitError(call, "size_of requires analysis context and 1 argument")
        arg = call.args[0]
        target_decl: Decl | None = None
        if isinstance(arg, SelfRef):
            target_decl = decl
        elif isinstance(arg, (Name, NamedType)) and isinstance(arg.target, Decl):
            target_decl = arg.target
        if target_decl is None:
            raise EmitError(call, "size_of target could not be resolved")
        size = analysis.layout.type_sizes.get(target_decl)
        if size is not None:
            return str(size)
        tag = decl_kind_tag(target_decl)
        if tag is not None:
            return f"sizeof({formatter.type_name(tag, module_name, target_decl.name)})"
        raise EmitError(call, f"cannot resolve size_of for declaration '{target_decl.name}'")

    def _resolve_offset_of(call: Call, ctx: ExprContext) -> str:
        if analysis is None or len(call.args) != 1:
            raise EmitError(call, "offset_of requires analysis context and 1 argument")
        arg = call.args[0]
        field_target: Field | None = None
        if isinstance(arg, Name) and isinstance(arg.target, Field):
            field_target = arg.target
        elif (
            isinstance(arg, MemberAccess)
            and isinstance(arg.operand, SelfRef)
            and isinstance(arg.target, Field)
        ):
            field_target = arg.target
        if field_target is None:
            raise EmitError(call, "offset_of target field could not be resolved")
        fl = analysis.layout.field_layout(field_target)
        if fl is not None and fl.offset is not None:
            return str(fl.offset)
        return f"offsetof({struct_c_type}, {field_target.name})"

    by_name: dict[str, Callable[[Call, ExprContext], str]] = {
        "size_of": _resolve_size_of,
        "offset_of": _resolve_offset_of,
    }

    def _dispatch(call: Call, fn: Function, ctx: ExprContext) -> str:
        if fn.phase is not Phase.LAYOUT:
            raise EmitError(call, f"expected LAYOUT phase for '{call.function}', got {fn.phase}")
        resolver = by_name.get(call.function)
        if resolver is None:
            raise EmitError(call, f"unsupported layout function '{call.function}'")
        return resolver(call, ctx)

    return {Phase.LAYOUT: _dispatch}


def collect_bitfield_accesses(expr: Expr | None) -> list[tuple[MemberAccess, Field, BitfieldDecl, str]]:
    if expr is None:
        return []
    found: list[tuple[MemberAccess, Field, BitfieldDecl, str]] = []
    seen: set[tuple[int, str]] = set()

    def _walk(node: Any) -> None:
        if node is None:
            return
        if isinstance(node, MemberAccess):
            operand = node.operand
            target_field = operand.target if isinstance(operand, Name) else None
            if (
                isinstance(target_field, Field)
                and isinstance(target_field.type, NamedType)
                and isinstance(target_field.type.target, BitfieldDecl)
            ):
                member_name = getattr(node, "name", None) or getattr(
                    getattr(node, "target", None), "name", None
                )
                if isinstance(member_name, str):
                    key = (id(target_field), member_name)
                    if key not in seen:
                        seen.add(key)
                        found.append((node, target_field, target_field.type.target, member_name))
        if isinstance(node, (list, tuple)):
            for item in node:
                _walk(item)
            return
        for attr in ("left", "right", "operand", "condition", "discriminant", "args", "value", "size"):
            val = getattr(node, attr, None)
            if val is not None:
                _walk(val)

    _walk(expr)
    return found


def bind_bitfield_accesses(
    expr: Expr | None,
    base_ctx: ExprContext,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> tuple[ExprContext, list[BitfieldBinding]]:
    accesses = collect_bitfield_accesses(expr)
    if not accesses:
        return base_ctx, []

    bindings: dict[Any, str] = dict(base_ctx.local_bindings) if base_ctx.local_bindings is not None else {}
    extracted: list[BitfieldBinding] = []

    for access_node, bf_field, bf_decl, member_name in accesses:
        if access_node in bindings:
            continue
        bf_c_type = formatter.type_name("bitfield", module_name, bf_decl.name)
        getter_fn_name = f"{bf_c_type}_get_{member_name}"
        local_var = f"_bf_{bf_field.name}_{member_name}"

        c_type = "uint64_t"
        if analysis is not None:
            bf_layout = analysis.layout.bitfields.get(bf_decl)
            if bf_layout is not None:
                for bf_mem, _m_layout in bf_layout.members.items():
                    if bf_mem.name == member_name:
                        w = const_int(bf_mem.width, analysis)
                        if w is not None and w > 0:
                            c_type = (
                                "uint8_t"
                                if w <= 8
                                else ("uint16_t" if w <= 16 else ("uint32_t" if w <= 32 else "uint64_t"))
                            )
                        break

        bindings[access_node] = local_var
        extracted.append(
            BitfieldBinding(
                key=f"{bf_field.name}.{member_name}",
                field_name=bf_field.name,
                member_name=member_name,
                bf_c_type=bf_c_type,
                getter_fn_name=getter_fn_name,
                local_var=local_var,
                c_type=c_type,
            )
        )

    bound_ctx = ExprContext(
        module_name=base_ctx.module_name,
        enclosing_decl=base_ctx.enclosing_decl,
        field_base=base_ctx.field_base,
        value_expr=base_ctx.value_expr,
        last_expr=base_ctx.last_expr,
        remaining_expr=base_ctx.remaining_expr,
        local_bindings=bindings,
        pointer_exprs=base_ctx.pointer_exprs,
        layout_call_expr=base_ctx.layout_call_expr,
        runtime_call_expr=base_ctx.runtime_call_expr,
    )
    return bound_ctx, extracted
