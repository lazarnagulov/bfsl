from __future__ import annotations

from typing import Any

from bfsl.analysis.semantics import Value
from bfsl.backends import AnalysisContext
from bfsl.backends.c.expr import ExprContext, ExprEmitter
from bfsl.ir.nodes import (
    BitfieldDecl,
    Builtin,
    BuiltinValue,
    ConstDecl,
    Decl,
    EnumMember,
    Expr,
    FormatDecl,
    IntLiteral,
)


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
