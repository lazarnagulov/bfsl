from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from bfsl.analysis.functions import FUNCTIONS, Function, Phase
from bfsl.analysis.order import CyclicDependencyError, sort_by_value_dependencies
from bfsl.analysis.semantics import Value
from bfsl.backends import AnalysisContext
from bfsl.backends.c.expr import EmitError, ExprContext, ExprEmitter
from bfsl.backends.c.naming import NameFormatter
from bfsl.backends.c.steps import (
    CheckExpectIntStep,
    ChecksumStep,
    CheckValidateStep,
    CheckWhereStep,
    CleanupStep,
    ConditionGuardStep,
    InitVecStep,
    ReadArrayStep,
    ReadBitfieldStep,
    ReadBytesStep,
    ReadCompositeStep,
    ReadFixedArrayStep,
    ReadFixedBytesStep,
    ReadIntStep,
    ReadRepeatArrayStep,
    SkipPaddingStep,
    Step,
    SwitchStep,
)
from bfsl.backends.c.steps import (
    SwitchCase as StepSwitchCase,
)
from bfsl.ir.nodes import (
    ArrayType,
    BitfieldDecl,
    Builtin,
    BuiltinValue,
    BytesType,
    Call,
    Checksum,
    ConstDecl,
    Decl,
    Endian,
    EnumDecl,
    EnumMember,
    Expr,
    Field,
    FormatDecl,
    IntKind,
    IntLiteral,
    IntType,
    MemberAccess,
    Module,
    Name,
    NamedType,
    Padding,
    Ref,
    Repeat,
    SelfRef,
    StructDecl,
    Switch,
    TypeRef,
    UnionAlternative,
    UnionDecl,
)

from .view_models import (
    BitfieldMemberView,
    BitfieldView,
    CompositeKind,
    CompositeView,
    ConstantView,
    EnumMemberView,
    EnumView,
    MemberView,
    ModuleView,
    ParseFunctionView,
    ParseModuleView,
    TypeDefKind,
    TypeDefView,
    UnionAlternativeView,
    UnionView,
)

_INT_KIND_TO_C: dict[IntKind, str] = {
    IntKind.U8: "uint8_t",
    IntKind.U16: "uint16_t",
    IntKind.U32: "uint32_t",
    IntKind.U64: "uint64_t",
    IntKind.I8: "int8_t",
    IntKind.I16: "int16_t",
    IntKind.I32: "int32_t",
    IntKind.I64: "int64_t",
}

_DECL_KIND_TAGS: dict[type[Decl], str] = {
    EnumDecl: "enum",
    BitfieldDecl: "bitfield",
    UnionDecl: "union",
    StructDecl: "struct",
    FormatDecl: "format",
    ConstDecl: "const",
}

LayoutResolver = Callable[[Call, Function, ExprContext], str | None]


def _cursor_helper_for(kind: IntKind, endian: Endian | None) -> str:
    if kind.size == 1:
        return f"bfsl_cursor_read_{kind.value}"
    return f"bfsl_cursor_read_{kind.value}_{'be' if endian == Endian.BIG else 'le'}"


def _try_int_literal(expr: Any) -> str | None:
    if isinstance(expr, IntLiteral):
        return str(expr.value)
    return None


def _const_int(expr: Expr | None, analysis: AnalysisContext | None) -> int | None:
    if expr is None:
        return None
    if analysis is not None:
        val: Value | None = analysis.semantics.value_of(expr)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    if isinstance(expr, IntLiteral):
        return expr.value
    return None


def _const_int_expr(
    node: ConstDecl | EnumMember,
    fallback_expr: Expr | None,
    analysis: AnalysisContext | None,
) -> str | None:
    if analysis is not None:
        val = analysis.semantics.value_of(node)
        if isinstance(val, int) and not isinstance(val, bool):
            return str(val)
    return _try_int_literal(fallback_expr)


def _c_type_for_bits(bits: int) -> str:
    if bits <= 8:
        return "uint8_t"
    if bits <= 16:
        return "uint16_t"
    if bits <= 32:
        return "uint32_t"
    return "uint64_t"


def _decl_kind_tag(target: Decl) -> str | None:
    return _DECL_KIND_TAGS.get(type(target))


def _named_c_type(module_name: str, target: Decl, formatter: NameFormatter) -> str:
    kind = _decl_kind_tag(target)
    if kind is not None:
        return formatter.type_name(kind, module_name, target.name)
    return f"{formatter.prefix}{module_name.lower()}_{target.name.lower()}{formatter.type_suffix}"


def _c_type_for_ref(type_ref: TypeRef, module_name: str, formatter: NameFormatter) -> str:
    match type_ref:
        case IntType(kind=kind):
            return _INT_KIND_TO_C.get(kind, "uint8_t")
        case BytesType() | ArrayType():
            return "bfsl_vec"
        case NamedType(target=Decl() as target):
            return _named_c_type(module_name, target, formatter)
        case _:
            return "uint8_t"


def _field_c_type_and_suffix(
    type_ref: TypeRef,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
) -> tuple[str, str | None, str]:
    if isinstance(type_ref, BytesType):
        const_len = _const_int(type_ref.length, analysis)
        if const_len is not None and const_len >= 0:
            suffix = f"[{const_len}]" if const_len > 0 else "[1]"
            return "uint8_t", suffix, "inline"
        return "bfsl_vec", None, "vec"

    if isinstance(type_ref, ArrayType):
        const_count = _const_int(type_ref.count, analysis)
        if const_count is not None and const_count > 0:
            elem_type, elem_suffix, elem_storage = _field_c_type_and_suffix(
                type_ref.element, module_name, formatter, analysis
            )
            if elem_storage == "inline":
                return elem_type, f"[{const_count}]{elem_suffix or ''}", "inline"
        return "bfsl_vec", None, "vec"

    return _c_type_for_ref(type_ref, module_name, formatter), None, "inline"


def _alternative_size(alt: UnionAlternative, analysis: AnalysisContext | None) -> int | None:
    if analysis is not None and isinstance(alt.type, NamedType) and isinstance(alt.type.target, Decl):
        return analysis.layout.type_sizes.get(alt.type.target)
    if isinstance(alt.type, IntType):
        return alt.type.kind.size
    if isinstance(alt.type, BytesType):
        return _const_int(alt.type.length, analysis)
    return None


def _collect_named_value_deps(type_ref: TypeRef, analysis: AnalysisContext | None) -> list[Decl]:
    match type_ref:
        case NamedType(target=Decl() as target):
            return [target]
        case ArrayType(element=element, count=count):
            n = _const_int(count, analysis)
            if n is not None and n > 0:
                return _collect_named_value_deps(element, analysis)
            return []
        case _:
            return []


def _decl_value_deps(decl: Decl, analysis: AnalysisContext | None) -> list[Decl]:
    match decl:
        case UnionDecl(alternatives=alternatives):
            deps: list[Decl] = []
            for alt in alternatives:
                deps.extend(_collect_named_value_deps(alt.type, analysis))
            return deps
        case StructDecl(members=members) | FormatDecl(members=members):
            deps = []
            for member in members:
                if isinstance(member, Field):
                    deps.extend(_collect_named_value_deps(member.type, analysis))
            return deps
        case _:
            return []


def _build_constant_view(
    decl: ConstDecl,
    upper_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> ConstantView:
    c_expr = _const_int_expr(decl, decl.value, analysis)
    return ConstantView.from_decl(
        decl,
        upper_name,
        c_expr,
        macro_name=formatter.const_macro_name(upper_name, decl.name),
    )


def _build_enum_view(
    decl: EnumDecl,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> EnumView:
    c_type = formatter.type_name("enum", module_name, decl.name)
    c_underlying = _INT_KIND_TO_C.get(decl.underlying, "uint8_t")
    members = [
        EnumMemberView.from_member(
            member,
            c_type,
            _const_int_expr(member, member.value, analysis),
            c_name=formatter.enum_member_name(c_type, member.name),
        )
        for member in decl.members
    ]
    return EnumView.from_decl(decl, c_type, c_underlying, members)


def _build_bitfield_view(
    decl: BitfieldDecl,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> BitfieldView:
    c_type_name = formatter.type_name("bitfield", module_name, decl.name)
    c_storage = _INT_KIND_TO_C.get(decl.storage, "uint8_t")
    bf_layout = analysis.layout.bitfields.get(decl) if analysis is not None else None
    byte_size = (
        bf_layout.size
        if bf_layout is not None
        else (analysis.layout.type_sizes.get(decl) if analysis is not None else None)
    )

    members: list[BitfieldMemberView] = []
    for member in decl.members:
        width_bits = _const_int(member.width, analysis)
        c_type = _c_type_for_bits(width_bits) if width_bits is not None and width_bits > 0 else c_storage
        member_layout = bf_layout.members.get(member) if bf_layout is not None else None
        bit_offset = member_layout.bit_offset if member_layout is not None else 0
        members.append(BitfieldMemberView.from_member(member, c_type, bit_offset, width_bits))

    read_fn_name = formatter.read_fn_name("bitfield", module_name, decl.name)
    return BitfieldView.from_decl(decl, c_type_name, read_fn_name, c_storage, byte_size, members)


def _build_composite_view(
    decl: StructDecl | FormatDecl,
    module_name: str,
    kind: CompositeKind,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> CompositeView:
    base = formatter.type_name(kind.value, module_name, decl.name)
    comp_layout = analysis.layout.composites.get(decl) if analysis is not None else None
    byte_size = comp_layout.size if comp_layout is not None else None
    if byte_size is None and analysis is not None:
        byte_size = analysis.layout.type_sizes.get(decl)

    members: list[MemberView] = []
    for idx, item in enumerate(decl.members):
        match item:
            case Field():
                fl = comp_layout.fields.get(item) if comp_layout is not None else None
                c_type, array_suffix, _ = _field_c_type_and_suffix(
                    item.type, module_name, formatter, analysis
                )
                members.append(MemberView.from_field(item, c_type, fl, array_suffix=array_suffix))
            case Padding():
                pad_size = _const_int(item.size, analysis)
                members.append(MemberView.from_padding(idx, pad_size))

    return CompositeView.from_decl(
        decl,
        kind,
        base,
        byte_size,
        members,
        module_name,
        read_fn_name=formatter.read_fn_name(kind.value, module_name, decl.name),
        free_fn_name=formatter.free_fn_name(base),
        parse_fn_name=formatter.parse_fn_name(decl.name) if kind == CompositeKind.FORMAT else None,
    )


def _build_union_view(
    decl: UnionDecl,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> UnionView:
    base = formatter.type_name("union", module_name, decl.name)
    byte_size = analysis.layout.type_sizes.get(decl) if analysis is not None else None
    alternatives = [
        UnionAlternativeView.from_alternative(
            alt,
            _alternative_size(alt, analysis),
            _c_type_for_ref(alt.type, module_name, formatter),
        )
        for alt in decl.alternatives
    ]
    read_fn_name = formatter.read_fn_name("union", module_name, decl.name)
    return UnionView.from_decl(decl, byte_size, base, read_fn_name, alternatives)


def _field_offset_expr(member: Field, analysis: AnalysisContext | None) -> str:
    if analysis is not None:
        fl = analysis.layout.field_layout(member)
        if fl is not None and fl.offset is not None:
            return str(fl.offset)
    return "cursor.pos"


def _make_layout_resolvers(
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
        tag = _decl_kind_tag(target_decl)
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


def _emit_expr(emitter: ExprEmitter | None, expr: Expr | None, ctx: ExprContext) -> str:
    if expr is None:
        raise ValueError("Expected non-None IR expression")
    if emitter is None:
        raise ValueError(f"ExprEmitter is required to emit {type(expr).__name__}")
    return emitter.emit(expr, ctx)


def _emit_length_expr(
    expr: Expr | None,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    ctx: ExprContext,
) -> str:
    const_val = _const_int(expr, analysis)
    if const_val is not None and const_val >= 0:
        return str(const_val)
    if isinstance(expr, Builtin) and expr.value == BuiltinValue.REMAINING:
        return ctx.remaining_expr
    return _emit_expr(emitter, expr, ctx)


def _named_type_steps(
    target_expr: str,
    field_name: str,
    target: Decl,
    module_name: str,
    formatter: NameFormatter,
    offset_expr: str,
) -> tuple[str, list[Step]]:
    c_type = _named_c_type(module_name, target, formatter)
    kind_tag = _decl_kind_tag(target)
    if kind_tag is None:
        return c_type, []
    read_fn = formatter.read_fn_name(kind_tag, module_name, target.name)
    if isinstance(target, BitfieldDecl):
        return c_type, [
            ReadBitfieldStep(
                field_name=field_name,
                c_target_expr=target_expr,
                read_fn_name=read_fn,
                offset_expr=offset_expr,
            )
        ]
    return c_type, [
        ReadCompositeStep(
            field_name=field_name,
            c_target_expr=target_expr,
            read_fn_name=read_fn,
            free_fn_name=formatter.free_fn_name(c_type),
            offset_expr=offset_expr,
        )
    ]


def _build_elem_steps(
    elem_type: TypeRef,
    decl_endian: Endian | None,
    module_name: str,
    formatter: NameFormatter,
) -> tuple[str, list[Step]]:
    match elem_type:
        case IntType(kind=kind):
            elem_c_type = _INT_KIND_TO_C.get(kind, "uint8_t")
            return elem_c_type, [
                ReadIntStep(
                    field_name="elem",
                    c_target_expr="elem",
                    cursor_helper=_cursor_helper_for(kind, decl_endian),
                    offset_expr="cursor.pos",
                )
            ]
        case NamedType(target=Decl() as target):
            return _named_type_steps("elem", "elem", target, module_name, formatter, "cursor.pos")
        case _:
            return "uint8_t", []


def _build_type_read_steps(
    target_expr: str,
    field_name: str,
    type_ref: TypeRef,
    decl_endian: Endian | None,
    member_endian: Endian | None,
    expect_expr: Expr | None,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    ctx: ExprContext,
    offset_expr: str,
    repeat: Repeat | None = None,
) -> list[Step]:
    match type_ref:
        case IntType(kind=kind):
            eff_endian = member_endian if member_endian is not None else decl_endian
            steps: list[Step] = [
                ReadIntStep(
                    field_name=field_name,
                    c_target_expr=target_expr,
                    cursor_helper=_cursor_helper_for(kind, eff_endian),
                    offset_expr=offset_expr,
                )
            ]
            expected_val = _const_int(expect_expr, analysis)
            if expected_val is not None:
                steps.append(
                    CheckExpectIntStep(
                        field_name=field_name,
                        actual_expr=target_expr,
                        expected_literal=str(expected_val),
                        offset_expr=offset_expr,
                    )
                )
            return steps

        case BytesType(length=length_expr):
            const_len = _const_int(length_expr, analysis)
            if const_len is not None and const_len >= 0:
                return [
                    ReadFixedBytesStep(
                        field_name=field_name,
                        target_expr=target_expr,
                        length=const_len,
                        offset_expr=offset_expr,
                    )
                ]
            length_c = _emit_length_expr(length_expr, analysis, emitter, ctx)
            return [
                InitVecStep(
                    field_name=field_name,
                    vec_expr=target_expr,
                    elem_size_expr="sizeof(uint8_t)",
                    reserve_expr=None,
                ),
                ReadBytesStep(
                    field_name=field_name,
                    vec_expr=target_expr,
                    length_expr=length_c,
                    raw_length_kind=type(length_expr).__name__,
                    offset_expr=offset_expr,
                ),
            ]

        case ArrayType(element=element, count=count_expr):
            elem_c_type, elem_steps = _build_elem_steps(
                element, member_endian or decl_endian, module_name, formatter
            )
            const_count = _const_int(count_expr, analysis)
            if const_count is not None and const_count > 0 and isinstance(element, (IntType, NamedType)):
                return [
                    ReadFixedArrayStep(
                        field_name=field_name,
                        target_expr=target_expr,
                        elem_c_type=elem_c_type,
                        count=const_count,
                        elem_steps=elem_steps,
                        elem_var_expr="elem",
                        offset_expr=offset_expr,
                    )
                ]

            if count_expr is None:
                if repeat is None:
                    raise ValueError(f"Array field '{field_name}' has neither count nor repeat clause")
                repeat_ctx = ExprContext(
                    module_name=ctx.module_name,
                    enclosing_decl=ctx.enclosing_decl,
                    field_base=ctx.field_base,
                    value_expr=ctx.value_expr,
                    last_expr="elem",
                    remaining_expr=ctx.remaining_expr,
                    local_bindings=ctx.local_bindings,
                    pointer_exprs=ctx.pointer_exprs | {"elem"},
                    layout_call_expr=ctx.layout_call_expr,
                    runtime_call_expr=ctx.runtime_call_expr,
                )
                cond_c = _emit_expr(emitter, repeat.condition, repeat_ctx)
                return [
                    InitVecStep(
                        field_name=field_name,
                        vec_expr=target_expr,
                        elem_size_expr=f"sizeof({elem_c_type})",
                        reserve_expr=None,
                    ),
                    ReadRepeatArrayStep(
                        field_name=field_name,
                        vec_expr=target_expr,
                        elem_c_type=elem_c_type,
                        repeat_kind=repeat.kind.value,
                        cond_expr=cond_c,
                        elem_steps=elem_steps,
                        elem_var_expr="elem",
                        offset_expr=offset_expr,
                    ),
                ]

            count_c = _emit_length_expr(count_expr, analysis, emitter, ctx)
            return [
                InitVecStep(
                    field_name=field_name,
                    vec_expr=target_expr,
                    elem_size_expr=f"sizeof({elem_c_type})",
                    reserve_expr=None,
                ),
                ReadArrayStep(
                    field_name=field_name,
                    vec_expr=target_expr,
                    elem_c_type=elem_c_type,
                    count_expr=count_c,
                    raw_count_kind=type(count_expr).__name__,
                    elem_steps=elem_steps,
                    elem_var_expr="elem",
                    offset_expr=offset_expr,
                ),
            ]

        case NamedType(target=Decl() as target):
            _, named_steps = _named_type_steps(
                target_expr, field_name, target, module_name, formatter, offset_expr
            )
            return named_steps

        case _:
            raise ValueError(f"Unsupported field type {type(type_ref).__name__} for '{field_name}'")


def _alternative_steps(
    alt: Ref | None,
    target_expr: str,
    field_name: str,
    module_name: str,
    formatter: NameFormatter,
    offset_expr: str,
) -> list[Step]:
    if alt is None or not isinstance(alt.target, Decl):
        return []
    _, steps = _named_type_steps(target_expr, field_name, alt.target, module_name, formatter, offset_expr)
    return steps


def _build_switch_step(
    switch: Switch,
    target_expr: str,
    field_name: str,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    ctx: ExprContext,
    offset_expr: str,
) -> SwitchStep:
    cases: list[StepSwitchCase] = []
    for case in switch.cases:
        c_int = _const_int(case.value, analysis)
        if c_int is None:
            raise ValueError(f"Switch case value for '{field_name}' must be a constant integer")
        cases.append(
            StepSwitchCase(
                c_case_expr=str(c_int),
                raw_case_kind=type(case.value).__name__,
                steps=_alternative_steps(
                    case.alternative, target_expr, field_name, module_name, formatter, offset_expr
                ),
            )
        )
    default_steps = _alternative_steps(
        switch.default, target_expr, field_name, module_name, formatter, offset_expr
    )
    selector_c = _emit_expr(emitter, switch.discriminant, ctx)
    return SwitchStep(
        field_name=field_name,
        c_selector_expr=selector_c,
        raw_selector_kind=type(switch.discriminant).__name__,
        cases=cases,
        default_steps=default_steps,
        offset_expr=offset_expr,
    )


def _build_checksum_step(
    checksum: Checksum,
    field_name: str,
    offset_expr: str,
    analysis: AnalysisContext | None = None,
) -> ChecksumStep:
    length_expr: str | None = None
    effective_offset = offset_expr

    if analysis is not None and checksum.covers:
        offsets: list[int] = []
        ends: list[int] = []
        for ref in checksum.covers:
            target = ref.target
            if isinstance(target, Field):
                fl = analysis.layout.field_layout(target)
                if fl is not None and fl.offset is not None and fl.size is not None:
                    offsets.append(fl.offset)
                    ends.append(fl.offset + fl.size)
        if offsets and ends:
            start = min(offsets)
            effective_offset = str(start)
            length_expr = str(max(ends) - start)

    return ChecksumStep(
        field_name=field_name,
        offset_expr=effective_offset,
        length_expr=length_expr,
        expected_expr=None,
        raw_spec_kind=checksum.algorithm,
    )


def _build_field_steps(
    member: Field,
    decl_endian: Endian | None,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    base_ctx: ExprContext,
) -> list[Step]:
    target = f"out->{member.name}"
    offset_expr = _field_offset_expr(member, analysis)
    steps = _build_type_read_steps(
        target_expr=target,
        field_name=member.name,
        type_ref=member.type,
        decl_endian=decl_endian,
        member_endian=member.endian,
        expect_expr=member.expect,
        module_name=module_name,
        formatter=formatter,
        analysis=analysis,
        emitter=emitter,
        ctx=base_ctx,
        offset_expr=offset_expr,
        repeat=member.repeat,
    )
    if not steps:
        return []

    if member.where is not None:
        where_ctx = ExprContext(
            module_name=base_ctx.module_name,
            enclosing_decl=base_ctx.enclosing_decl,
            field_base=base_ctx.field_base,
            value_expr=target,
            last_expr=base_ctx.last_expr,
            remaining_expr=base_ctx.remaining_expr,
            local_bindings=base_ctx.local_bindings,
            pointer_exprs=base_ctx.pointer_exprs,
            layout_call_expr=base_ctx.layout_call_expr,
            runtime_call_expr=base_ctx.runtime_call_expr,
        )
        steps.append(
            CheckWhereStep(
                field_name=member.name,
                c_cond_expr=_emit_expr(emitter, member.where, where_ctx),
                raw_cond_kind=type(member.where).__name__,
                offset_expr=offset_expr,
            )
        )

    if member.switch is not None:
        steps.append(
            _build_switch_step(
                member.switch,
                target,
                member.name,
                module_name,
                formatter,
                analysis,
                emitter,
                base_ctx,
                offset_expr,
            )
        )

    if member.checksum is not None:
        steps.append(
            _build_checksum_step(
                member.checksum,
                target,
                offset_expr,
                analysis,
            )
        )
    return steps


def _build_member_step(
    idx: int,
    member: Field | Padding,
    decl_endian: Endian | None,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    base_ctx: ExprContext,
) -> list[Step]:
    if isinstance(member, Padding):
        pad_len = _const_int(member.size, analysis)
        if pad_len is None or pad_len < 0:
            raise ValueError(f"Padding 'pad_{idx}' has invalid or non-constant size")
        body_steps: list[Step] = [
            SkipPaddingStep(
                pad_name=f"pad_{idx}",
                length_expr=str(pad_len),
                raw_size_kind=type(member.size).__name__,
            )
        ]
        cond_expr = member.condition
        field_name = f"pad_{idx}"
    else:
        body_steps = _build_field_steps(
            member, decl_endian, module_name, formatter, analysis, emitter, base_ctx
        )
        if not body_steps:
            return []
        cond_expr = member.condition
        field_name = member.name

    if cond_expr is not None:
        return [
            ConditionGuardStep(
                field_name=field_name,
                c_condition_expr=_emit_expr(emitter, cond_expr, base_ctx),
                raw_cond_kind=type(cond_expr).__name__,
                body_steps=body_steps,
            )
        ]
    return body_steps


def _build_validation_steps(
    validations: Sequence[Expr],
    emitter: ExprEmitter | None,
    base_ctx: ExprContext,
) -> list[CheckValidateStep]:
    return [
        CheckValidateStep(
            name=f"validation_{idx}",
            c_cond_expr=_emit_expr(emitter, expr, base_ctx),
            raw_cond_kind=type(expr).__name__,
            offset_expr="cursor.pos",
        )
        for idx, expr in enumerate(validations)
    ]


def build_parse_module_view(
    formats: Sequence[FormatDecl],
    module_name: str = "module",
    analysis: AnalysisContext | None = None,
    formatter: NameFormatter | None = None,
) -> ParseModuleView:
    fmt = formatter or NameFormatter()
    return ParseModuleView(
        name=module_name,
        parse_functions=[build_parse_function_view(f, module_name, analysis, fmt) for f in formats],
    )


def build_parse_function_view(
    decl: FormatDecl,
    module_name: str,
    analysis: AnalysisContext | None = None,
    formatter: NameFormatter | None = None,
) -> ParseFunctionView:
    fmt = formatter or NameFormatter()
    struct_c_type = fmt.type_name("format", module_name, decl.name)
    free_fn_name = fmt.free_fn_name(struct_c_type)
    fn_name = fmt.parse_fn_name(decl.name)

    emitter = ExprEmitter(analysis.semantics, fmt, layout=analysis.layout) if analysis is not None else None
    layout_resolvers = _make_layout_resolvers(decl, struct_c_type, module_name, fmt, analysis)

    def _layout_call(call: Call, fn: Function, ctx: ExprContext) -> str:
        resolver = layout_resolvers.get(fn.phase)
        if resolver is None:
            raise EmitError(call, f"no layout resolver for phase {fn.phase}")
        result = resolver(call, fn, ctx)
        if result is None:
            raise EmitError(call, f"layout resolver returned None for '{call.function}'")
        return result

    base_ctx = ExprContext(
        module_name=module_name,
        enclosing_decl=decl,
        field_base="out",
        layout_call_expr=_layout_call if analysis is not None and FUNCTIONS else None,
    )

    steps: list[Step] = []
    for idx, member in enumerate(decl.members):
        steps.extend(
            _build_member_step(idx, member, decl.endian, module_name, fmt, analysis, emitter, base_ctx)
        )
    steps.extend(_build_validation_steps(decl.validations, emitter, base_ctx))
    steps.append(CleanupStep(free_fn_name=free_fn_name))

    return ParseFunctionView(
        fn_name=fn_name,
        struct_c_type=struct_c_type,
        steps=steps,
    )


def build_module_view(
    module: Module,
    module_name: str = "module",
    analysis: AnalysisContext | None = None,
    formatter: NameFormatter | None = None,
) -> ModuleView:
    fmt = formatter or NameFormatter()
    upper_name = module_name.upper()
    constants: list[ConstantView] = []
    enums: list[EnumView] = []
    bitfields: list[BitfieldView] = []
    type_entries: list[tuple[Decl, TypeDefView]] = []

    for decl in module.declarations:
        match decl:
            case ConstDecl():
                constants.append(_build_constant_view(decl, upper_name, fmt, analysis))
            case EnumDecl():
                enums.append(_build_enum_view(decl, module_name, fmt, analysis))
            case BitfieldDecl():
                bitfields.append(_build_bitfield_view(decl, module_name, fmt, analysis))
            case StructDecl():
                comp = _build_composite_view(decl, module_name, CompositeKind.STRUCT, fmt, analysis)
                type_entries.append((decl, TypeDefView(kind=TypeDefKind.STRUCT, view=comp)))
            case FormatDecl():
                comp = _build_composite_view(decl, module_name, CompositeKind.FORMAT, fmt, analysis)
                type_entries.append((decl, TypeDefView(kind=TypeDefKind.FORMAT, view=comp)))
            case UnionDecl():
                union = _build_union_view(decl, module_name, fmt, analysis)
                type_entries.append((decl, TypeDefView(kind=TypeDefKind.UNION, view=union)))

    try:
        sorted_entries = sort_by_value_dependencies(
            type_entries,
            key_fn=lambda entry: str(id(entry[0])),
            value_deps_fn=lambda entry: [str(id(dep)) for dep in _decl_value_deps(entry[0], analysis)],
        )
        ordered_type_defs = [td for _, td in sorted_entries]
    except CyclicDependencyError as exc:
        names_by_key = {str(id(decl)): td.view.name for decl, td in type_entries}
        names = ", ".join(names_by_key.get(key, key) for key in exc.cycle)
        raise ValueError(
            f"Cannot generate C header for module '{module_name}': cyclic dependency among {names}"
        ) from exc

    return ModuleView.from_decls(module_name, constants, enums, bitfields, ordered_type_defs)
