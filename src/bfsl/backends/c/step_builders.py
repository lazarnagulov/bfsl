from __future__ import annotations

from collections.abc import Sequence

from bfsl.analysis.functions import FUNCTIONS, Function
from bfsl.backends import AnalysisContext
from bfsl.backends.c.expr import EmitError, ExprContext, ExprEmitter
from bfsl.backends.c.expr_context import (
    bind_bitfield_accesses,
    const_int,
    decl_kind_tag,
    emit_expr,
    emit_length_expr,
    make_layout_resolvers,
)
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
from bfsl.backends.c.view_models import ParseFunctionView, ParseModuleView
from bfsl.ir.nodes import (
    ArrayType,
    BitfieldDecl,
    BytesType,
    Call,
    Checksum,
    Decl,
    Endian,
    Expr,
    Field,
    FormatDecl,
    IntKind,
    IntType,
    NamedType,
    Padding,
    Ref,
    Repeat,
    Switch,
    TypeRef,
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


def _cursor_helper_for(kind: IntKind, endian: Endian | None) -> str:
    if kind.size == 1:
        return f"bfsl_cursor_read_{kind.value}"
    return f"bfsl_cursor_read_{kind.value}_{'be' if endian == Endian.BIG else 'le'}"


def _named_c_type(module_name: str, target: Decl, formatter: NameFormatter) -> str:
    kind = decl_kind_tag(target)
    if kind is not None:
        return formatter.type_name(kind, module_name, target.name)
    return f"{formatter.prefix}{module_name.lower()}_{target.name.lower()}{formatter.type_suffix}"


def _field_offset_expr(member: Field, analysis: AnalysisContext | None) -> str:
    if analysis is not None:
        fl = analysis.layout.field_layout(member)
        if fl is not None and fl.offset is not None:
            return str(fl.offset)
    return "cursor.pos"


def _named_type_steps(
    target_expr: str,
    field_name: str,
    target: Decl,
    module_name: str,
    formatter: NameFormatter,
    offset_expr: str,
) -> tuple[str, list[Step]]:
    c_type = _named_c_type(module_name, target, formatter)
    kind_tag = decl_kind_tag(target)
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
            expected_val = const_int(expect_expr, analysis)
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
            const_len = const_int(length_expr, analysis)
            if const_len is not None and const_len >= 0:
                return [
                    ReadFixedBytesStep(
                        field_name=field_name,
                        target_expr=target_expr,
                        length=const_len,
                        offset_expr=offset_expr,
                    )
                ]
            length_c = emit_length_expr(length_expr, analysis, emitter, ctx)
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
            const_count = const_int(count_expr, analysis)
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
                cond_c = emit_expr(emitter, repeat.condition, repeat_ctx)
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

            count_c = emit_length_expr(count_expr, analysis, emitter, ctx)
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
        c_int = const_int(case.value, analysis)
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
    selector_c = emit_expr(emitter, switch.discriminant, ctx)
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
    field_ctx, _ = bind_bitfield_accesses(
        member.type.length
        if isinstance(member.type, BytesType)
        else (member.type.count if isinstance(member.type, ArrayType) else None),
        base_ctx,
        module_name,
        formatter,
        analysis,
    )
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
        ctx=field_ctx,
        offset_expr=offset_expr,
        repeat=member.repeat,
    )
    if not steps:
        return []

    if member.where is not None:
        where_ctx = ExprContext(
            module_name=field_ctx.module_name,
            enclosing_decl=field_ctx.enclosing_decl,
            field_base=field_ctx.field_base,
            value_expr=target,
            last_expr=field_ctx.last_expr,
            remaining_expr=field_ctx.remaining_expr,
            local_bindings=field_ctx.local_bindings,
            pointer_exprs=field_ctx.pointer_exprs,
            layout_call_expr=field_ctx.layout_call_expr,
            runtime_call_expr=field_ctx.runtime_call_expr,
        )
        steps.append(
            CheckWhereStep(
                field_name=member.name,
                c_cond_expr=emit_expr(emitter, member.where, where_ctx),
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
                field_ctx,
                offset_expr,
            )
        )

    if member.checksum is not None:
        steps.append(
            _build_checksum_step(
                member.checksum,
                member.name,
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
        pad_len = const_int(member.size, analysis)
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
        eff_ctx = base_ctx
    else:
        cond_expr = member.condition
        eff_ctx, _ = bind_bitfield_accesses(cond_expr, base_ctx, module_name, formatter, analysis)
        body_steps = _build_field_steps(
            member, decl_endian, module_name, formatter, analysis, emitter, eff_ctx
        )
        if not body_steps:
            return []
        field_name = member.name

    if cond_expr is not None:
        return [
            ConditionGuardStep(
                field_name=field_name,
                c_condition_expr=emit_expr(emitter, cond_expr, eff_ctx),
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
            c_cond_expr=emit_expr(emitter, expr, base_ctx),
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
    layout_resolvers = make_layout_resolvers(decl, struct_c_type, module_name, fmt, analysis)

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
